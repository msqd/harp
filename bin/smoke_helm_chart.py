#!/usr/bin/env python3
"""
Start the pod the Helm chart renders with its default values, on docker, and fetch its probes and ports.

The chart is rendered with only the image overridden. Its Deployment container then runs as Kubernetes would run it:
its command as entrypoint (no init process), its environment, its ConfigMap mounted read-only, its emptyDir volumes as
tmpfs and its security context. Fails when the container cannot start (a command the image lacks), stops, or when a
probe or a port does not answer.

With --kind, installs the chart with its bundled PostgreSQL on a Kubernetes cluster (kind) instead, in a namespace of
its own, deleted at the end. The cluster pulls the image, or has it loaded already (`kind load docker-image <image>`).
Fails unless HARP starts once the database accepts connections, without a restart nor a warning about configuration
found for an application which is not loaded, records a proxied request, and
still finds it after `helm upgrade` and a restart of its pod, with the same generated password.

Usage:
    python bin/smoke_helm_chart.py <image> [chart]                      # needs helm and docker on PATH
    python bin/smoke_helm_chart.py --kind <context> <image> [chart]     # needs helm and kubectl on PATH
"""

import hashlib
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import yaml

CHART = Path(__file__).resolve().parents[1] / "misc" / "helm" / "charts" / "harp-proxy"
TIMEOUT = 60


def render(chart: Path, image: str) -> list[dict]:
    repository, tag = image.rsplit(":", 1)
    output = subprocess.run(
        [
            "helm",
            "template",
            "harp",
            str(chart),
            "--set",
            f"image.repository={repository}",
            "--set",
            f"image.tag={tag}",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [manifest for manifest in yaml.safe_load_all(output) if manifest]


def pod_spec(manifests: list[dict]) -> dict:
    (deployment,) = [manifest for manifest in manifests if manifest["kind"] == "Deployment"]
    return deployment["spec"]["template"]["spec"]


def container(manifests: list[dict]) -> dict:
    (only,) = pod_spec(manifests)["containers"]
    return only


def security_options(pod_context: dict, container_context: dict) -> list[str]:
    context = {**pod_context, **container_context}
    options = []
    if context.get("readOnlyRootFilesystem"):
        options.append("--read-only")
    for capability in context.get("capabilities", {}).get("drop", []):
        options += ["--cap-drop", capability]
    if context.get("allowPrivilegeEscalation") is False:
        options += ["--security-opt", "no-new-privileges"]
    if "runAsUser" in context:
        user = str(context["runAsUser"])
        options += ["--user", f"{user}:{context['runAsGroup']}" if "runAsGroup" in context else user]
    return options


def volume_options(manifests: list[dict], write_file: Callable[[str, str], str]) -> list[str]:
    config_maps = {
        manifest["metadata"]["name"]: manifest["data"] for manifest in manifests if manifest["kind"] == "ConfigMap"
    }
    volumes = {volume["name"]: volume for volume in pod_spec(manifests).get("volumes") or []}
    options = []
    for mount in container(manifests).get("volumeMounts") or []:
        volume = volumes[mount["name"]]
        if "emptyDir" in volume:
            options += ["--tmpfs", mount["mountPath"]]
        elif "configMap" in volume and "subPath" in mount:
            content = config_maps[volume["configMap"]["name"]][mount["subPath"]]
            options += ["-v", f"{write_file(mount['subPath'], content)}:{mount['mountPath']}:ro"]
        else:
            raise ValueError(f"the smoke does not know how to mount {mount['name']!r} at {mount['mountPath']}")
    return options


def docker_run_args(manifests: list[dict], write_file: Callable[[str, str], str]) -> list[str]:
    """`docker run` options, image and arguments for the Deployment's container, as Kubernetes would start it."""
    spec = container(manifests)
    entrypoint, *arguments = spec["command"]
    options = security_options(pod_spec(manifests).get("securityContext") or {}, spec.get("securityContext") or {})
    for variable in spec.get("env") or []:
        options += ["-e", f"{variable['name']}={variable['value']}"]
    for port in spec.get("ports") or []:
        options += ["-p", f"127.0.0.1::{port['containerPort']}"]
    options += volume_options(manifests, write_file)
    return [*options, "--entrypoint", entrypoint, spec["image"], *arguments]


def probes(manifests: list[dict]) -> list[tuple[int, str]]:
    """(container port, path) of each distinct HTTP probe."""
    spec = container(manifests)
    ports = {port["name"]: port["containerPort"] for port in spec.get("ports") or [] if "name" in port}
    found = []
    for kind in ("startupProbe", "livenessProbe", "readinessProbe"):
        http = (spec.get(kind) or {}).get("httpGet")
        if http:
            probe = (ports.get(http["port"], http["port"]), http.get("path", "/"))
            if probe not in found:
                found.append(probe)
    return found


def docker(*args: str) -> str:
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True).stdout.strip()


def fetch(name: str, port: int, path: str) -> None:
    deadline = time.monotonic() + TIMEOUT
    status = None
    while time.monotonic() < deadline:
        if docker("inspect", "--format", "{{.State.Running}}", name) != "true":
            raise RuntimeError(f"the container stopped before port {port} answered")
        address = docker("port", name, f"{port}/tcp").splitlines()[0]
        try:
            with urllib.request.urlopen(f"http://{address}{path}", timeout=3) as response:
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
        except OSError:
            status = None
        if status == 200:
            print(f"ok: port {port} {path} (200)")
            return
        time.sleep(1)
    raise RuntimeError(f"port {port} {path} did not answer 200 (last status {status})")


def smoke(image: str, chart: Path) -> None:
    manifests = render(chart, image)
    if container(manifests)["image"] != image:
        raise RuntimeError(f"the chart renders {container(manifests)['image']}, not {image}")
    name = f"harp-chart-smoke-{os.getpid()}"
    with tempfile.TemporaryDirectory() as directory:
        os.chmod(directory, 0o755)

        def write_file(filename: str, content: str) -> str:
            path = Path(directory) / filename
            path.write_text(content)
            path.chmod(0o644)  # the container user is not the host user
            return str(path)

        # A stable tag would look for a newer release on pypi.org: no network access wanted from a smoke test.
        args = ["run", "-d", "--name", name, "-e", "HARP_NO_UPDATE_CHECK=1", *docker_run_args(manifests, write_file)]
        print("docker", *args)
        try:
            started = subprocess.run(["docker", *args], capture_output=True, text=True)
            if started.returncode != 0:
                raise RuntimeError(f"the rendered container did not start: {started.stderr.strip()}")
            spec = container(manifests)
            checks = probes(manifests)
            checks += [(port["containerPort"], "/healthz") for port in spec.get("ports") or []]
            for port, path in dict.fromkeys(checks):
                fetch(name, port, path)
        finally:
            subprocess.run(["docker", "logs", "--tail", "50", name], check=False)
            subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)


RELEASE = "harp"
FULLNAME = "harp-harp-proxy"
POSTGRESQL = f"{FULLNAME}-database"
KIND_TIMEOUT = "300s"


class Cluster:
    """helm and kubectl on one context and namespace."""

    def __init__(self, context: str, namespace: str):
        self.context = context
        self.namespace = namespace

    def helm(self, *args: str) -> str:
        command = ["helm", "--kube-context", self.context, "--namespace", self.namespace, *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout

    def kubectl(self, *args: str, check: bool = True) -> str:
        command = ["kubectl", "--context", self.context, "--namespace", self.namespace, *args]
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        if check and result.returncode != 0:
            raise RuntimeError(f"kubectl {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout.strip()

    def in_harp_pod(self, script: str) -> str:
        return self.kubectl("exec", f"deploy/{FULLNAME}", "-c", "harp-proxy", "--", "python3", "-c", script)

    def send_request(self) -> None:
        """One request to the `self` endpoint, from inside the HARP pod."""
        self.in_harp_pod(
            "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/transactions', timeout=10)"
        )

    def transactions(self) -> set[str]:
        """Ids of the transactions HARP lists in its dashboard API."""
        script = (
            "import json, urllib.request\n"
            "with urllib.request.urlopen('http://127.0.0.1:4080/api/transactions', timeout=10) as response:\n"
            "    print(' '.join(item['id'] for item in json.load(response)['items']))\n"
        )
        return set(self.in_harp_pod(script).split())

    def wait_for_transactions(self, count: int) -> set[str]:
        deadline = time.monotonic() + TIMEOUT
        while len(listed := self.transactions()) < count:
            if time.monotonic() > deadline:
                raise RuntimeError(f"{len(listed)} transactions listed, expected {count}")
            time.sleep(1)
        print(f"ok: {len(listed)} transactions listed")
        return listed

    def password_digest(self) -> str:
        """A digest of the generated password: the password itself is never printed nor kept."""
        encoded = self.kubectl("get", "secret", POSTGRESQL, "-o", "jsonpath={.data.password}")
        return hashlib.sha256(encoded.encode()).hexdigest()

    def harp_restarts(self) -> int:
        selector = f"app.kubernetes.io/name=harp-proxy,app.kubernetes.io/instance={RELEASE}"
        counts = self.kubectl(
            "get", "pods", "-l", selector, "-o", "jsonpath={.items[*].status.containerStatuses[*].restartCount}"
        )
        return sum(int(count) for count in counts.split())


def smoke_kind(image: str, chart: Path, context: str) -> None:
    repository, tag = image.rsplit(":", 1)
    cluster = Cluster(context, f"harp-chart-smoke-{os.getpid()}")
    values = [
        "--set", f"image.repository={repository}",
        "--set", f"image.tag={tag}",
        "--set", "postgresql.enabled=true",
        "--set", "harp.container.env.HARP_NO_UPDATE_CHECK=1",
        # Read from inside the pod only, in a namespace of its own.
        "--set", "harp.settings.dashboard.auth.type=none",
        # An endpoint proxying to the dashboard port: a recorded request needs no network outside the pod.
        "--set-json", 'endpoints=[{"name": "self", "port": "8080", "url": "http://127.0.0.1:4080/"}]',
    ]  # fmt: skip
    try:
        cluster.helm("install", RELEASE, str(chart), "--create-namespace", "--wait", "--timeout", KIND_TIMEOUT, *values)
        print("ok: installed, HARP ready")
        if "not loaded" in cluster.kubectl("logs", f"deploy/{FULLNAME}"):
            raise RuntimeError("HARP warns about configuration found for an application which is not loaded")
        if cluster.harp_restarts():
            raise RuntimeError("HARP restarted before the database accepted connections")
        cluster.send_request()
        stored = cluster.wait_for_transactions(1)
        password = cluster.password_digest()

        cluster.helm("upgrade", RELEASE, str(chart), "--reuse-values", "--wait", "--timeout", KIND_TIMEOUT)
        if cluster.password_digest() != password:
            raise RuntimeError("helm upgrade changed the generated password")
        print("ok: upgraded, same password")

        cluster.kubectl("rollout", "restart", f"deploy/{FULLNAME}")
        cluster.kubectl("rollout", "status", f"deploy/{FULLNAME}", "--timeout", KIND_TIMEOUT)
        if not stored <= cluster.transactions():
            raise RuntimeError("HARP no longer lists its transactions once restarted")
        cluster.send_request()
        if not stored < cluster.wait_for_transactions(len(stored) + 1):
            raise RuntimeError("HARP lost its transactions once restarted")
        print("ok: transactions kept across a HARP restart, new ones recorded")
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"{' '.join(error.cmd[:2])} failed: {error.stderr.strip()}") from error
    finally:
        print(cluster.kubectl("get", "pods", "-o", "wide", check=False))
        print(cluster.kubectl("logs", f"deploy/{FULLNAME}", "--tail", "50", check=False))
        subprocess.run(
            ["kubectl", "--context", context, "delete", "namespace", cluster.namespace, "--wait=false"],
            check=False,
            capture_output=True,
        )


if __name__ == "__main__":
    arguments = sys.argv[1:]
    try:
        if arguments[:1] == ["--kind"] and len(arguments) in (3, 4):
            smoke_kind(arguments[2], Path(arguments[3]) if len(arguments) == 4 else CHART, arguments[1])
        elif arguments[:1] != ["--kind"] and len(arguments) in (1, 2):
            smoke(arguments[0], Path(arguments[1]) if len(arguments) == 2 else CHART)
        else:
            sys.exit(__doc__)
    except RuntimeError as error:
        sys.exit(f"failed: {error}")
