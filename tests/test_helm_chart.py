"""The Helm chart starts the image this repository builds."""

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "misc" / "helm" / "charts" / "harp-proxy"
VALUES = yaml.safe_load((CHART / "values.yaml").read_text())

spec = importlib.util.spec_from_file_location("smoke_helm_chart", ROOT / "bin" / "smoke_helm_chart.py")
smoke_helm_chart = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke_helm_chart)


def image_entrypoint():
    match = re.search(r"^ENTRYPOINT (\[.*\])$", (ROOT / "Dockerfile").read_text(), re.MULTILINE)
    assert match is not None, "Dockerfile has no exec-form ENTRYPOINT"
    return json.loads(match.group(1))


def test_default_command_is_the_image_entrypoint():
    assert VALUES["harp"]["container"]["command"] == image_entrypoint()


def test_default_subcommand_starts_the_server():
    assert VALUES["harp"]["container"]["subcommand"] == ["server"]


def rendered(container=None, pod_security_context=None, volumes=None):
    """`helm template` output as a list of manifests, reduced to what the smoke reads."""
    container = {
        "name": "harp-proxy",
        "image": "ghcr.io/msqd/harp:candidate",
        "command": ["harp-proxy", "server"],
        "env": None,
        "ports": [{"name": "http", "containerPort": 4080}, {"name": "httpbin", "containerPort": 8080}],
        "volumeMounts": [{"mountPath": "/etc/harp.yaml", "name": "config", "subPath": "harp.yaml"}],
        **(container or {}),
    }
    volumes = volumes or [{"name": "config", "configMap": {"name": "harp-harp-proxy"}}]
    return [
        {"kind": "ServiceAccount", "metadata": {"name": "harp-harp-proxy"}},
        {"kind": "ConfigMap", "metadata": {"name": "harp-harp-proxy"}, "data": {"harp.yaml": "proxy: {}\n"}},
        {
            "kind": "Deployment",
            "spec": {
                "template": {
                    "spec": {
                        "securityContext": pod_security_context or {},
                        "containers": [container],
                        "volumes": volumes,
                    }
                }
            },
        },
        {"kind": "Pod", "spec": {"containers": [{"name": "wget", "image": "busybox"}]}},
    ]


def run_args(manifests):
    """docker run arguments, with the files the smoke writes on the host kept in a dict."""
    files = {}

    def write_file(name, content):
        files[name] = content
        return f"/host/{name}"

    return smoke_helm_chart.docker_run_args(manifests, write_file), files


def option_values(args, option):
    return [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == option]


def test_runs_the_rendered_command_without_init():
    args, _ = run_args(rendered())
    assert option_values(args, "--entrypoint") == ["harp-proxy"]
    assert args[-2:] == ["ghcr.io/msqd/harp:candidate", "server"]
    assert "--init" not in args


def test_publishes_every_container_port_on_loopback():
    args, _ = run_args(rendered())
    assert option_values(args, "-p") == ["127.0.0.1::4080", "127.0.0.1::8080"]


def test_passes_the_rendered_environment():
    args, _ = run_args(rendered({"env": [{"name": "HARP_FOO", "value": "bar"}]}))
    assert "HARP_FOO=bar" in option_values(args, "-e")


def test_mounts_the_rendered_config_map_read_only():
    args, files = run_args(rendered())
    assert files == {"harp.yaml": "proxy: {}\n"}
    assert option_values(args, "-v") == ["/host/harp.yaml:/etc/harp.yaml:ro"]


def test_mounts_empty_dirs_as_tmpfs():
    volumes = [{"name": "config", "configMap": {"name": "harp-harp-proxy"}}, {"name": "tmp", "emptyDir": {}}]
    mounts = [
        {"mountPath": "/etc/harp.yaml", "name": "config", "subPath": "harp.yaml"},
        {"mountPath": "/tmp", "name": "tmp"},
    ]
    args, _ = run_args(rendered({"volumeMounts": mounts}, volumes=volumes))
    assert option_values(args, "--tmpfs") == ["/tmp"]


def test_applies_the_rendered_security_context():
    container = {
        "securityContext": {
            "allowPrivilegeEscalation": False,
            "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
            "runAsGroup": 1000,
        }
    }
    args, _ = run_args(rendered(container, pod_security_context={"runAsUser": 1000, "runAsGroup": 2000}))
    assert "--read-only" in args
    assert option_values(args, "--cap-drop") == ["ALL"]
    assert option_values(args, "--security-opt") == ["no-new-privileges"]
    assert option_values(args, "--user") == ["1000:1000"]


def test_default_security_context_adds_nothing():
    args, _ = run_args(rendered())
    for option in ("--read-only", "--cap-drop", "--security-opt", "--user"):
        assert option not in args


def test_probes_are_fetched_on_their_named_port():
    probe = {"httpGet": {"path": "/healthz", "port": "http"}}
    manifests = rendered({"livenessProbe": probe, "readinessProbe": probe})
    assert smoke_helm_chart.probes(manifests) == [(4080, "/healthz")]


WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "cicd.yml").read_text())
JOBS = WORKFLOW["jobs"]


def steps_running(job, script):
    return [step for step in JOBS[job]["steps"] if script in step.get("run", "")]


def test_chart_is_linted_scanned_and_packaged_before_any_merge():
    assert "helm-chart" in JOBS["all-checks-passed"]["needs"]
    assert JOBS["helm-chart"]["permissions"] == {"contents": "read"}
    assert steps_running("helm-chart", "bin/package_helm_chart")
    (scan,) = [step for step in JOBS["helm-chart"]["steps"] if step.get("uses", "").startswith("aquasecurity/")]
    assert scan["with"]["scan-type"] == "config"
    assert scan["with"]["severity"] == "HIGH,CRITICAL"
    assert scan["with"]["exit-code"] == "1"


def test_every_candidate_image_starts_from_the_rendered_chart_before_it_is_pushed():
    for job in ("build-docker-image-development", "build-docker-image-release"):
        names = [step["name"] for step in JOBS[job]["steps"]]
        (smoke,) = steps_running(job, "bin/smoke_helm_chart.py")
        assert names.index(smoke["name"]) < names.index("Push the tested Docker image"), job


def test_chart_is_pushed_on_release_tags_only_after_the_image():
    job = JOBS["publish-helm-chart"]
    assert job["if"] == "github.ref_type == 'tag'"
    assert job["needs"] == "build-docker-image-release"
    assert job["permissions"] == {"contents": "read", "packages": "write"}
    (package,) = steps_running("publish-helm-chart", "bin/package_helm_chart")
    assert '"$GITHUB_REF_NAME"' in package["run"]
    (push,) = steps_running("publish-helm-chart", "helm push")
    assert "oci://ghcr.io/msqd/charts" in push["run"]


def test_no_other_job_pushes_a_chart():
    pushing = {name for name, job in JOBS.items() if "helm push" in str(job.get("steps"))}
    assert pushing == {"publish-helm-chart"}


requires_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
FULLNAME = "my-harp-harp-proxy"
NOTES_VALUES = {
    "default": [],
    "nodeport": ["--set", "service.type=NodePort"],
    "loadbalancer": ["--set", "service.type=LoadBalancer"],
    "ingress": ["--set", "ingress.enabled=true"],
}


def helm_install_dry_run(*args):
    """The rendered manifests and the post-install notes, as `helm install` would print them."""
    command = ["helm", "install", "my-harp", str(CHART), "--dry-run=client", "--namespace", "prod", *args]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    output = result.stdout
    documents, notes = output.split("\nNOTES:\n")
    hooks, manifest = documents.split("HOOKS:\n")[1].split("MANIFEST:\n")
    return [m for m in yaml.safe_load_all(hooks + "---\n" + manifest) if m], notes


def notes_services(notes):
    """Names of the Services the notes tell the user to query or forward to."""
    return {a or b for a, b in re.findall(r"\bsvc/([\w-]+)|\b(?:svc|services) ([\w-]+)", notes)}


@requires_helm
@pytest.mark.parametrize("mode", NOTES_VALUES)
def test_notes_only_name_services_the_chart_renders(mode):
    manifests, notes = helm_install_dry_run(*NOTES_VALUES[mode])
    rendered_services = {m["metadata"]["name"] for m in manifests if m["kind"] == "Service"}
    named = notes_services(notes)
    assert f"{FULLNAME}-httpbin" in named
    assert mode == "ingress" or f"{FULLNAME}-dashboard" in named
    assert named <= rendered_services


@requires_helm
def test_notes_forward_the_dashboard_and_each_endpoint_port():
    _, notes = helm_install_dry_run()
    assert f"kubectl --namespace prod port-forward svc/{FULLNAME}-dashboard 4080:4080" in notes
    assert "http://127.0.0.1:4080" in notes
    assert f"kubectl --namespace prod port-forward svc/{FULLNAME}-httpbin 8080:80" in notes


@requires_helm
def test_notes_name_the_endpoint_service_name_override():
    manifests, notes = helm_install_dry_run(
        "--set",
        "endpoints[0].name=httpbin",
        "--set",
        "endpoints[0].port=8080",
        "--set",
        "endpoints[0].serviceName=custom-svc",
    )
    rendered_services = {m["metadata"]["name"] for m in manifests if m["kind"] == "Service"}
    assert "custom-svc" in rendered_services
    assert "custom-svc" in notes_services(notes)
    assert f"{FULLNAME}-httpbin" not in notes_services(notes)


@requires_helm
def test_notes_say_where_the_generated_dashboard_login_is():
    _, notes = helm_install_dry_run()
    assert "kubectl --namespace prod logs deploy/my-harp-harp-proxy | grep" in notes
    assert "dashboard.auth" in notes


@requires_helm
def test_notes_say_the_dashboard_login_is_configured_when_auth_is_set():
    _, notes = helm_install_dry_run("--set", "harp.settings.dashboard.auth.type=basic")
    assert "logs deploy" not in notes


@requires_helm
def test_notes_give_the_ingress_dashboard_url():
    _, notes = helm_install_dry_run("--set", "ingress.enabled=true")
    urls = [urlparse(line.strip()) for line in notes.splitlines() if line.strip().startswith("http://")]
    assert [(url.scheme, url.hostname, url.path) for url in urls] == [("http", "chart-example.local", "/")]


@requires_helm
def test_notes_give_the_nodeport_dashboard_command():
    _, notes = helm_install_dry_run("--set", "service.type=NodePort")
    assert f"services {FULLNAME}-dashboard" in notes
    assert f"services {FULLNAME} " not in notes


@requires_helm
def test_notes_give_the_loadbalancer_dashboard_command():
    _, notes = helm_install_dry_run("--set", "service.type=LoadBalancer")
    assert f"svc {FULLNAME}-dashboard" in notes
    assert f"svc {FULLNAME} " not in notes


@requires_helm
def test_notes_give_the_loadbalancer_hostname_when_there_is_no_ip():
    _, notes = helm_install_dry_run("--set", "service.type=LoadBalancer")
    assert "{.status.loadBalancer.ingress[0].ip}{.status.loadBalancer.ingress[0].hostname}" in notes


@requires_helm
def test_helm_test_probes_the_dashboard_service_without_writing():
    manifests, _ = helm_install_dry_run()
    (pod,) = [m for m in manifests if m["kind"] == "Pod"]
    (container,) = pod["spec"]["containers"]
    assert container["args"] == ["--spider", f"{FULLNAME}-dashboard:4080/healthz"]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert re.fullmatch(r"busybox:\d[\w.]*@sha256:[0-9a-f]{64}", container["image"])


def rendered_kind(kind, *args):
    manifests, _ = helm_install_dry_run(*args)
    (manifest,) = [m for m in manifests if m["kind"] == kind]
    return manifest


@requires_helm
def test_autoscaler_uses_the_stable_autoscaling_api():
    hpa = rendered_kind("HorizontalPodAutoscaler", "--set", "autoscaling.enabled=true")
    assert hpa["apiVersion"] == "autoscaling/v2"
    assert hpa["spec"]["metrics"] == [
        {"type": "Resource", "resource": {"name": "cpu", "target": {"type": "Utilization", "averageUtilization": 80}}}
    ]


@requires_helm
def test_autoscaler_targets_memory_too_when_asked():
    hpa = rendered_kind(
        "HorizontalPodAutoscaler",
        *("--set", "autoscaling.enabled=true"),
        *("--set", "autoscaling.targetMemoryUtilizationPercentage=70"),
    )
    memory = hpa["spec"]["metrics"][1]["resource"]
    assert memory == {"name": "memory", "target": {"type": "Utilization", "averageUtilization": 70}}


@requires_helm
def test_ingress_renders_the_stable_networking_api_with_class_and_path_type():
    ingress = rendered_kind("Ingress", "--set", "ingress.enabled=true", "--set", "ingress.className=nginx")
    assert ingress["apiVersion"] == "networking.k8s.io/v1"
    assert ingress["spec"]["ingressClassName"] == "nginx"
    (path,) = ingress["spec"]["rules"][0]["http"]["paths"]
    assert path["pathType"] == "ImplementationSpecific"
    assert path["backend"]["service"] == {"name": f"{FULLNAME}-dashboard", "port": {"number": 4080}}


def test_ingress_template_has_no_kubernetes_version_branches():
    assert "semverCompare" not in (CHART / "templates" / "ingress.yaml").read_text()


@requires_helm
def test_config_map_carries_the_chart_labels():
    config_map = rendered_kind("ConfigMap")
    deployment = rendered_kind("Deployment")
    assert config_map["metadata"]["labels"] == deployment["metadata"]["labels"]
    assert config_map["metadata"]["labels"]["app.kubernetes.io/name"] == "harp-proxy"


def test_docs_name_the_endpoint_services_the_chart_renders():
    docs = (ROOT / "docs" / "start" / "helm.rst").read_text()
    assert "foobar-proxy" not in docs
    assert "<release>-harp-proxy-foobar" in docs


def test_github_release_is_latest_only_when_it_is_the_highest_stable_version():
    (compute,) = steps_running("create-github-release", "bin/docker_tags.py")
    assert "$(git tag)" in compute["run"]
    assert '"$GITHUB_REF_NAME"' in compute["run"]
    (release,) = [s for s in JOBS["create-github-release"]["steps"] if s.get("name") == "Create GitHub Release"]
    assert release["with"]["make_latest"] == f"${{{{ steps.{compute['id']}.outputs.latest }}}}"
    assert "contains(github.ref_name, '-rc')" in release["with"]["prerelease"]
