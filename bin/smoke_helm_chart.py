#!/usr/bin/env python3
"""
Start the pod the Helm chart renders with its default values, on docker, and fetch its probes and ports.

The chart is rendered with only the image overridden. Its Deployment container then runs as Kubernetes would run it:
its command as entrypoint (no init process), its environment, its ConfigMap mounted read-only, its emptyDir volumes as
tmpfs and its security context. Fails when the container cannot start (a command the image lacks), stops, or when a
probe or a port does not answer.

Usage:
    python bin/smoke_helm_chart.py <image> [chart]   # needs helm and docker on PATH
"""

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


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    try:
        smoke(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) == 3 else CHART)
    except RuntimeError as error:
        sys.exit(f"failed: {error}")
