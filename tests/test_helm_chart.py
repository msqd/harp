"""The Helm chart starts the image this repository builds."""

import base64
import importlib.util
import json
import os
import re
import shutil
import subprocess
import textwrap
from pathlib import Path
from urllib.parse import urlparse

import pytest
import yaml

from harp_apps.proxy.settings import ProxySettings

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
    assert VALUES["container"]["command"] == image_entrypoint()


def test_default_subcommand_starts_the_server():
    assert VALUES["container"]["subcommand"] == ["server"]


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
    (scan,) = [step for step in trivy_scans("helm-chart") if step["with"].get("scan-type") == "config"]
    assert scan["with"]["severity"] == "HIGH,CRITICAL"
    assert scan["with"]["exit-code"] == "1"


def trivy_scans(job):
    return [step for step in JOBS[job]["steps"] if step.get("uses", "").startswith("aquasecurity/trivy-action@")]


def test_the_postgresql_image_the_chart_renders_is_scanned_before_any_merge():
    steps = JOBS["helm-chart"]["steps"]
    (read,) = [step for step in steps if step.get("id") == "postgresql-image"]
    assert '"$RUNNER_TEMP/rendered/postgresql.yaml"' in read["run"]
    assert 'select(.kind == "StatefulSet")' in read["run"]
    (scan,) = [step for step in trivy_scans("helm-chart") if "image-ref" in step["with"]]
    assert scan["with"]["image-ref"] == "${{ steps.postgresql-image.outputs.image }}"
    assert steps.index(read) < steps.index(scan)
    (harp_scan,) = trivy_scans("build-docker-image-development")
    for option in ("severity", "ignore-unfixed", "exit-code"):
        assert scan["with"][option] == harp_scan["with"][option], option
    # Never run: the chart starts PostgreSQL as its own user, and serves no TLS.
    assert scan["with"]["skip-files"].split(",") == ["/usr/local/bin/gosu", "/etc/ssl/private/ssl-cert-snakeoil.key"]


def test_chart_renders_are_tested_with_the_pinned_helm():
    (install,) = steps_running("test-backend-e2e", "bin/install_helm")
    steps = JOBS["test-backend-e2e"]["steps"]
    (tests,) = steps_running("test-backend-e2e", "pytest tests")
    assert steps.index(install) < steps.index(tests)


def test_lower_bounds_suite_renders_the_chart_with_the_pinned_helm():
    # The runner's helm 3 needs a cluster for `helm install --dry-run=client`.
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "upper-bounds.yml").read_text())["jobs"]["lower-bounds"][
        "steps"
    ]
    runs = [step.get("run", "") for step in steps]
    (install,) = [i for i, run in enumerate(runs) if "bin/install_helm" in run]
    (tests,) = [i for i, run in enumerate(runs) if "pytest" in run]
    assert install < tests


def test_every_candidate_image_starts_from_the_rendered_chart_before_it_is_pushed():
    for job in ("build-docker-image-development", "build-docker-image-release"):
        names = [step["name"] for step in JOBS[job]["steps"]]
        (smoke,) = steps_running(job, "bin/smoke_helm_chart.py")
        assert names.index(smoke["name"]) < names.index("Push the tested Docker image"), job


# Writes the chart registry, and signs the provenance attestation of the chart (workflow-wide: none).
PUBLISH_HELM_CHART_PERMISSIONS = {"contents": "read", "packages": "write", "id-token": "write", "attestations": "write"}


def test_chart_is_pushed_on_release_tags_only_after_the_image():
    job = JOBS["publish-helm-chart"]
    assert job["if"] == "github.ref_type == 'tag'"
    assert job["needs"] == "build-docker-image-release"
    assert job["permissions"] == PUBLISH_HELM_CHART_PERMISSIONS
    (package,) = steps_running("publish-helm-chart", "bin/package_helm_chart")
    assert '"$GITHUB_REF_NAME"' in package["run"]
    (push,) = steps_running("publish-helm-chart", "helm push")
    assert "oci://ghcr.io/msqd/charts" in push["run"]


def test_chart_of_a_release_is_packaged_with_the_digest_of_the_image_the_release_pushed():
    build = JOBS["build-docker-image-release"]
    assert build["outputs"]["digest"] == "${{ steps.digest.outputs.digest }}"
    (package,) = steps_running("publish-helm-chart", "bin/package_helm_chart")
    assert package["env"]["IMAGE_DIGEST"] == "${{ needs.build-docker-image-release.outputs.digest }}"
    assert '"$IMAGE_DIGEST"' in package["run"]


def test_release_packaging_fails_closed_without_an_image_digest():
    (package,) = steps_running("publish-helm-chart", "bin/package_helm_chart")
    guard = ': "${IMAGE_DIGEST:?'
    assert guard in package["run"]
    assert package["run"].index(guard) < package["run"].index("bin/package_helm_chart")


GHCR_DIGEST = "sha256:" + "a" * 64
HUB_DIGEST = "sha256:" + "b" * 64


def run_digest_step(tmp_path, repo_digests):
    """Run the release job's digest step with a `docker inspect` that answers `repo_digests`."""
    (step,) = [step for step in JOBS["build-docker-image-release"]["steps"] if step.get("id") == "digest"]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(f"#!/bin/sh\necho '{json.dumps(repo_digests)}'\n")
    docker.chmod(0o755)
    output = tmp_path / "output"
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "IMAGE": "ghcr.io/msqd/harp:0.14.1",
        "GITHUB_REPOSITORY": "msqd/harp",
        "GITHUB_OUTPUT": str(output),
    }
    result = subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, text=True)
    return result, output


def test_image_digest_step_outputs_the_digest_both_registries_agree_on(tmp_path):
    result, output = run_digest_step(
        tmp_path,
        [f"ghcr.io/msqd/harp@{GHCR_DIGEST}", f"makersquad/harp-proxy@{GHCR_DIGEST}"],
    )
    assert result.returncode == 0, result.stderr
    assert output.read_text() == f"digest={GHCR_DIGEST}\n"


@pytest.mark.parametrize(
    "repo_digests",
    [
        [f"ghcr.io/msqd/harp@{GHCR_DIGEST}", f"makersquad/harp-proxy@{HUB_DIGEST}"],
        [f"ghcr.io/msqd/harp@{GHCR_DIGEST}"],
    ],
    ids=["digests differ", "no Docker Hub entry"],
)
def test_image_digest_step_fails_unless_docker_hub_holds_the_same_digest(tmp_path, repo_digests):
    result, output = run_digest_step(tmp_path, repo_digests)
    assert result.returncode != 0
    assert not output.exists() or output.read_text() == ""


def test_no_other_job_pushes_a_chart():
    pushing = {name for name, job in JOBS.items() if "helm push" in str(job.get("steps"))}
    assert pushing == {"publish-helm-chart"}


def test_rendered_chart_is_validated_strictly_against_the_kubernetes_schemas():
    (validate,) = steps_running("helm-chart", "kubeconform")
    assert "kubeconform -strict" in validate["run"]
    # A removed apiVersion fails there: the HPA, the Ingress and the bundled PostgreSQL are rendered, at the oldest
    # supported Kubernetes (Chart.yaml kubeVersion) as at the cluster's.
    for option in ("autoscaling.enabled=true", "ingress.enabled=true", "postgresql.enabled=true"):
        assert option in validate["run"], option
    assert "1.23.0" in validate["run"]
    assert 'kubeVersion: ">=1.23.' in (CHART / "Chart.yaml").read_text()
    assert '"$RUNNER_TEMP/rendered"' in validate["run"]


def test_chart_is_installed_on_a_cluster_with_pod_security_restricted_before_any_merge():
    assert "helm-chart-cluster" in JOBS["all-checks-passed"]["needs"]
    job = JOBS["helm-chart-cluster"]
    assert job["permissions"] == {"contents": "read"}
    (cluster,) = steps_running("helm-chart-cluster", "kind create cluster")
    (install,) = steps_running("helm-chart-cluster", "ct install")
    assert steps_running("helm-chart-cluster", "ct lint")
    assert "pod-security.kubernetes.io/enforce=restricted" in cluster["run"]
    assert "--namespace harp-chart" in install["run"] and "kubectl create namespace harp-chart" in cluster["run"]
    assert "@sha256:" in job["env"]["KIND_NODE_IMAGE"]
    assert job["steps"].index(cluster) < job["steps"].index(install)


def test_kubeconform_validates_the_network_policy():
    (validate,) = steps_running("helm-chart", "kubeconform")
    assert "--set networkPolicy.enabled=true" in validate["run"]


def test_chart_ci_values_cover_the_defaults_the_autoscaler_the_ingress_and_the_bundled_postgresql():
    values = {path.name: yaml.safe_load(path.read_text()) for path in (CHART / "ci").glob("*-values.yaml")}
    assert values["default-values.yaml"].get("postgresql", {}).get("enabled") is not True
    assert values["postgresql-values.yaml"]["postgresql"]["enabled"] is True
    assert values["autoscaling-ingress-values.yaml"]["autoscaling"]["enabled"] is True
    assert values["autoscaling-ingress-values.yaml"]["ingress"]["enabled"] is True
    assert values["networkpolicy-values.yaml"]["networkPolicy"]["enabled"] is True


def test_cluster_job_skips_its_steps_on_a_pull_request_that_leaves_the_chart_alone():
    steps = JOBS["helm-chart-cluster"]["steps"]
    (concerned,) = [step for step in steps if step.get("id") == "concerned"]
    assert '"$GITHUB_EVENT_NAME" != pull_request' in concerned["run"]
    assert "misc/helm/" in concerned["run"]
    later = steps[steps.index(concerned) + 1 :]
    assert later
    for step in later:
        assert step["if"] == "steps.concerned.outputs.run == 'true'", step["name"]


def test_cluster_job_sees_a_file_moved_out_of_the_chart_as_changed():
    (concerned,) = [step for step in JOBS["helm-chart-cluster"]["steps"] if step.get("id") == "concerned"]
    assert "git diff --no-renames --name-only" in concerned["run"]


def test_cluster_job_fails_when_it_cannot_tell_what_the_pull_request_changed():
    (concerned,) = [step for step in JOBS["helm-chart-cluster"]["steps"] if step.get("id") == "concerned"]
    diff = [line for line in concerned["run"].splitlines() if "git diff" in line]
    assert len(diff) == 1
    # not on the left of a pipe, where its failure would be hidden behind grep's
    assert "|" not in diff[0].split("git diff")[1].split("||")[0]
    assert "exit 1" in diff[0]


def test_chart_ci_tools_are_installed_pinned_by_checksum_like_helm():
    script = (ROOT / "bin" / "install_chart_ci_tools").read_text()
    assert script.count("sha256sum --check --strict") == 1
    for tool in ("KUBECONFORM", "KIND", "CT"):
        assert re.search(rf'^{tool}_VERSION="[^"]+"$', script, re.MULTILINE), tool
        assert re.search(rf'^{tool}_SHA256="[0-9a-f]{{64}}"', script, re.MULTILINE), tool
    requirements = (ROOT / "misc" / "helm" / "ct-requirements.txt").read_text()
    assert requirements.count("--hash=sha256:") >= requirements.count("==")
    (install,) = steps_running("helm-chart-cluster", "ct-requirements.txt")
    assert "--require-hashes" in install["run"]


def test_every_third_party_action_of_the_chart_jobs_is_pinned_by_commit():
    for job in ("helm-chart", "helm-chart-cluster"):
        for step in JOBS[job]["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step["uses"]), step["uses"]


def test_chart_has_no_subchart():
    chart = yaml.safe_load((CHART / "Chart.yaml").read_text())
    assert "dependencies" not in chart
    assert not (CHART / "Chart.lock").exists()
    assert not (CHART / "charts").exists()
    for path in (ROOT / "bin" / "package_helm_chart", ROOT / ".github" / "workflows" / "cicd.yml"):
        assert "subchart" not in path.read_text(), path


requires_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
POSTGRESQL = ["--set", "postgresql.enabled=true"]


def helm_template(*args):
    """`helm template` of release `my-harp` as a list of manifests."""
    command = ["helm", "template", "my-harp", str(CHART), "--namespace", "prod", *args]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return [manifest for manifest in yaml.safe_load_all(result.stdout) if manifest]


def of_kind(manifests, kind):
    return [manifest for manifest in manifests if manifest["kind"] == kind]


def postgresql_pod(manifests):
    (statefulset,) = of_kind(manifests, "StatefulSet")
    return statefulset["spec"]["template"]


@requires_helm
def test_bundled_postgresql_runs_the_official_image_pinned_by_tag_and_digest():
    (container,) = postgresql_pod(helm_template(*POSTGRESQL))["spec"]["containers"]
    image = VALUES["postgresql"]["image"]
    assert image["repository"] == "postgres"
    assert container["image"] == f"postgres:{image['tag']}@{image['digest']}"
    assert re.fullmatch(r"\d+\.\d+-[a-z]+", image["tag"])
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", image["digest"])


@requires_helm
def test_bundled_postgresql_is_hardened_like_the_proxy_pod():
    pod = postgresql_pod(helm_template(*POSTGRESQL))["spec"]
    (container,) = pod["containers"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert pod["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
    assert container["securityContext"] == VALUES["securityContext"]
    empty_dirs = {volume["name"] for volume in pod["volumes"] if "emptyDir" in volume}
    mounted = {mount["mountPath"]: mount["name"] for mount in container["volumeMounts"]}
    assert mounted["/var/run/postgresql"] in empty_dirs
    assert mounted["/tmp"] in empty_dirs


@requires_helm
def test_bundled_postgresql_keeps_its_data_on_a_persistent_volume_claim():
    manifests = helm_template(*POSTGRESQL)
    (statefulset,) = of_kind(manifests, "StatefulSet")
    (claim,) = statefulset["spec"]["volumeClaimTemplates"]
    assert claim["spec"]["resources"]["requests"]["storage"] == VALUES["postgresql"]["persistence"]["size"]
    (container,) = postgresql_pod(manifests)["spec"]["containers"]
    assert {"name": claim["metadata"]["name"], "mountPath": "/var/lib/postgresql"} in container["volumeMounts"]


@requires_helm
def test_bundled_postgresql_has_a_headless_service_only_it_is_behind():
    manifests = helm_template(*POSTGRESQL)
    (statefulset,) = of_kind(manifests, "StatefulSet")
    pod_labels = postgresql_pod(manifests)["metadata"]["labels"]
    (headless,) = [service for service in of_kind(manifests, "Service") if service["spec"].get("clusterIP") == "None"]
    assert statefulset["spec"]["serviceName"] == headless["metadata"]["name"]
    assert headless["spec"]["ports"] == [{"name": "postgresql", "port": 5432, "targetPort": "postgresql"}]
    assert headless["spec"]["selector"].items() <= pod_labels.items()
    for service in of_kind(manifests, "Service"):
        if service is not headless:
            assert not service["spec"]["selector"].items() <= pod_labels.items(), service["metadata"]["name"]


@requires_helm
def test_no_postgresql_by_default():
    manifests = helm_template()
    assert not of_kind(manifests, "StatefulSet")
    assert not of_kind(manifests, "Secret")


def harp_pod(manifests):
    (deployment,) = of_kind(manifests, "Deployment")
    return deployment["spec"]["template"]["spec"]


def environment(container):
    return {variable["name"]: variable for variable in container.get("env") or []}


@requires_helm
def test_bundled_postgresql_password_is_generated_in_a_secret_kept_by_helm():
    (secret,) = of_kind(helm_template(*POSTGRESQL), "Secret")
    assert secret["metadata"]["name"] == "my-harp-harp-proxy-database"
    assert secret["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep"
    assert re.fullmatch(r"[A-Za-z0-9]{32}", base64.b64decode(secret["data"]["password"]).decode())


EXISTING_SECRET = [
    "--set",
    "postgresql.auth.existingSecret=db",
    "--set",
    "postgresql.auth.existingSecretPasswordKey=pw",
]


@requires_helm
@pytest.mark.parametrize(
    "args, secret",
    [
        ([], {"name": "my-harp-harp-proxy-database", "key": "password"}),
        (EXISTING_SECRET, {"name": "db", "key": "pw"}),
    ],
)
def test_harp_and_postgresql_read_the_password_from_the_secret(args, secret):
    manifests = helm_template(*POSTGRESQL, *args)
    (postgresql,) = postgresql_pod(manifests)["spec"]["containers"]
    database = environment(postgresql)
    assert database["POSTGRES_PASSWORD"] == {"name": "POSTGRES_PASSWORD", "valueFrom": {"secretKeyRef": secret}}
    assert database["POSTGRES_USER"]["value"] == "harp"
    assert database["POSTGRES_DB"]["value"] == "harp"
    (harp,) = harp_pod(manifests)["containers"]
    # Kubernetes expands $(POSTGRESQL_PASSWORD) when it starts the container: the pod spec holds the reference only.
    assert harp["env"][:2] == [
        {"name": "POSTGRESQL_PASSWORD", "valueFrom": {"secretKeyRef": secret}},
        {
            "name": "HARP_STORAGE__URL",
            "value": "postgresql+asyncpg://harp:$(POSTGRESQL_PASSWORD)@my-harp-harp-proxy-database:5432/harp",
        },
    ]


@requires_helm
def test_an_existing_secret_is_used_as_is():
    assert not of_kind(helm_template(*POSTGRESQL, *EXISTING_SECRET), "Secret")


@requires_helm
def test_the_password_is_in_no_manifest_nor_value_but_its_secret():
    command = ["helm", "install", "my-harp", str(CHART), "--dry-run=client", "--debug", *POSTGRESQL]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "COMPUTED VALUES:" in result.stdout
    manifest = result.stdout.split("MANIFEST:\n")[1].split("\nNOTES:\n")[0]
    manifests = [document for document in yaml.safe_load_all(manifest) if document]
    (secret,) = of_kind(manifests, "Secret")
    encoded = secret["data"]["password"]
    assert base64.b64decode(encoded).decode() not in result.stdout
    assert result.stdout.count(encoded) == 1


@requires_helm
def test_harp_waits_for_the_bundled_postgresql_to_accept_connections():
    pod = harp_pod(helm_template(*POSTGRESQL))
    (wait,) = pod["initContainers"]
    assert wait["image"] == f"postgres:{VALUES['postgresql']['image']['tag']}@{VALUES['postgresql']['image']['digest']}"
    assert "pg_isready --host my-harp-harp-proxy-database --port 5432" in " ".join(wait["command"])
    assert wait["securityContext"] == VALUES["securityContext"]


@requires_helm
def test_bundled_postgresql_is_probed_on_its_tcp_port():
    (container,) = postgresql_pod(helm_template(*POSTGRESQL))["spec"]["containers"]
    for probe in ("readinessProbe", "livenessProbe"):
        command = " ".join(container[probe]["exec"]["command"])
        assert "pg_isready --host 127.0.0.1 --port 5432" in command, probe


# Last commit whose chart vendored the Bitnami postgresql subchart (16.0.6).
BITNAMI_CHART_COMMIT = "8147e0f30829c28c05403d2b53b758515a11aa24"


def stateful_resource_names(chart, release, from_chart=""):
    """Secret, Service, StatefulSet and PersistentVolumeClaim names `chart` renders with PostgreSQL enabled.

    `from_chart` keeps only the resources whose `helm.sh/chart` label starts with it (a subchart's).
    """
    command = ["helm", "template", release, str(chart), *POSTGRESQL]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    names = set()
    for manifest in yaml.safe_load_all(result.stdout):
        if not manifest or not manifest["metadata"].get("labels", {}).get("helm.sh/chart", "").startswith(from_chart):
            continue
        if manifest["kind"] in ("Secret", "Service", "StatefulSet"):
            names.add((manifest["kind"], manifest["metadata"]["name"]))
        if manifest["kind"] == "StatefulSet":
            for claim in manifest["spec"]["volumeClaimTemplates"]:
                for ordinal in range(manifest["spec"].get("replicas", 1)):
                    claim_name = f"{claim['metadata']['name']}-{manifest['metadata']['name']}-{ordinal}"
                    names.add(("PersistentVolumeClaim", claim_name))
    return names


@pytest.fixture(scope="module")
def bitnami_chart(tmp_path_factory):
    """The chart as it was with the Bitnami subchart, extracted from git history."""
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", BITNAMI_CHART_COMMIT, "misc/helm/charts/harp-proxy"],
        capture_output=True,
    )
    assert archive.returncode == 0, archive.stderr.decode()
    target = tmp_path_factory.mktemp("bitnami-chart")
    subprocess.run(["tar", "-x", "-C", str(target)], input=archive.stdout, check=True)
    return target / "misc" / "helm" / "charts" / "harp-proxy"


@requires_helm
@pytest.mark.parametrize("release", ["harp-proxy", "my-proxy", "harp"])
def test_bundled_postgresql_shares_no_name_with_the_bitnami_subchart(bitnami_chart, release):
    """An upgrade from the Bitnami subchart neither adopts nor rewrites its database, whatever the release name."""
    bitnami = stateful_resource_names(bitnami_chart, release, from_chart="postgresql-")
    assert {kind for kind, _ in bitnami} == {"Secret", "Service", "StatefulSet", "PersistentVolumeClaim"}
    assert not bitnami & stateful_resource_names(CHART, release)


@requires_helm
def test_bundled_postgresql_keeps_its_suffix_under_a_long_release_name():
    release = "a-release-name-long-enough-to-be-truncated-by-chart"
    for kind, name in stateful_resource_names(CHART, release):
        if kind != "PersistentVolumeClaim" and not name.endswith(("-dashboard", "-httpbin")):
            # The StatefulSet controller appends an 11-character hash to it in a 63-character label.
            assert name.endswith("-database") and len(name) <= 52, (kind, name)


@requires_helm
def test_no_storage_url_nor_wait_from_the_chart_by_default():
    pod = harp_pod(helm_template())
    (harp,) = pod["containers"]
    assert "HARP_STORAGE__URL" not in environment(harp)
    assert "initContainers" not in pod


SETTINGS_SECRET = ["--set", "configSecret=harp-settings"]


@requires_helm
def test_no_settings_secret_by_default():
    pod = harp_pod(helm_template())
    (harp,) = pod["containers"]
    assert "--file" not in harp["command"]
    assert [volume["name"] for volume in pod["volumes"]] == ["config", "tmp"]


@requires_helm
def test_settings_secret_is_mounted_read_only_and_loaded_as_a_configuration_file():
    pod = harp_pod(helm_template(*SETTINGS_SECRET))
    (harp,) = pod["containers"]
    volumes = {volume["name"]: volume for volume in pod["volumes"]}
    (mount,) = [mount for mount in harp["volumeMounts"] if "secret" in volumes[mount["name"]]]
    assert volumes[mount["name"]]["secret"] == {
        "secretName": "harp-settings",
        "items": [{"key": "harp.yaml", "path": "harp.yaml"}],
    }
    assert mount["readOnly"] is True
    assert option_values(harp["command"], "--file") == [mount["mountPath"] + "/harp.yaml"]


def configuration_from_the_pod(manifests, secret_content, tmp_path, monkeypatch):
    """HARP's settings as `harp-proxy server` builds them from the rendered pod, the Secret holding `secret_content`."""
    from harp.commandline.options.server import CommonServerOptions
    from harp.commandline.server import server
    from harp.config.builders import configuration
    from harp.config.builders.configuration import ConfigurationBuilder

    (config_map,) = of_kind(manifests, "ConfigMap")
    system_file = tmp_path / "etc-harp.yaml"
    system_file.write_text(config_map["data"]["harp.yaml"])
    monkeypatch.setattr(configuration, "DEFAULT_SYSTEM_CONFIG_FILENAMES", (str(system_file),))
    secret_file = tmp_path / "secret-harp.yaml"
    secret_file.write_text(yaml.safe_dump(secret_content))
    (harp,) = harp_pod(manifests)["containers"]
    entrypoint, subcommand, *arguments = harp["command"]
    assert [entrypoint, subcommand] == ["harp-proxy", "server"]
    (mounted,) = option_values(arguments, "--file")
    arguments = [str(secret_file) if argument == mounted else argument for argument in arguments]
    context = server.make_context("server", arguments)
    options = CommonServerOptions(**context.params)
    return ConfigurationBuilder.from_commandline_options(options).build()


@requires_helm
def test_harp_merges_the_settings_secret_over_the_config_map(tmp_path, monkeypatch):
    url = "postgresql+asyncpg://harp:s3cret@db.example.com:5432/harp"
    manifests = helm_template(*SETTINGS_SECRET, "--set", "config.storage.url=sqlite+aiosqlite:///:memory:")
    settings = configuration_from_the_pod(manifests, {"storage": {"url": url}}, tmp_path, monkeypatch)
    assert str(settings["storage"].url) == url
    assert [endpoint.name for endpoint in settings["proxy"].endpoints] == ["httpbin"]


@requires_helm
def test_settings_secret_content_is_in_no_rendered_manifest():
    # The chart only names the Secret: it never reads it (no `lookup`), so its values cannot reach a manifest.
    template = (CHART / "templates" / "deployment.yaml").read_text()
    assert "lookup" not in template
    assert not of_kind(helm_template(*SETTINGS_SECRET), "Secret")


@requires_helm
def test_settings_secret_is_not_hashed_into_the_pod_annotations():
    # The chart does not own the Secret: a change in it needs `kubectl rollout restart`.
    pod = helm_template(*SETTINGS_SECRET)
    (deployment,) = of_kind(pod, "Deployment")
    default = of_kind(helm_template(), "Deployment")[0]
    annotations = deployment["spec"]["template"]["metadata"]["annotations"]
    assert annotations == default["spec"]["template"]["metadata"]["annotations"]


@requires_helm
def test_environment_accepts_a_value_from_a_secret():
    reference = {"secretKeyRef": {"name": "db", "key": "url"}}
    (harp,) = harp_pod(
        helm_template(
            "--set-json",
            f'container.env={{"HARP_STORAGE__URL": {{"valueFrom": {json.dumps(reference)}}}, "HARP_FOO": "bar"}}',
        )
    )["containers"]
    variables = environment(harp)
    assert variables["HARP_STORAGE__URL"] == {"name": "HARP_STORAGE__URL", "valueFrom": reference}
    assert variables["HARP_FOO"] == {"name": "HARP_FOO", "value": "bar"}


@requires_helm
def test_environment_mapping_without_value_from_fails_rendering():
    # The schema refuses it first: the template's own guard holds without it.
    error = helm_template_error(
        "--skip-schema-validation", "--set-json", 'container.env={"HARP_FOO": {"value": "bar"}}'
    )
    assert "container.env.HARP_FOO" in error
    assert "valueFrom" in error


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
    manifests, notes = helm_install_dry_run("--set", "services.httpbin.name=custom-svc")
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
    _, notes = helm_install_dry_run("--set", "config.dashboard.auth.type=basic")
    assert "logs deploy" not in notes
    assert "config, under dashboard.auth" in notes


@requires_helm
def test_notes_point_at_the_settings_secret_for_the_dashboard_login():
    _, notes = helm_install_dry_run(*SETTINGS_SECRET)
    assert "Unless the Secret harp-settings sets dashboard.auth" in notes
    assert "logs deploy/my-harp-harp-proxy" in notes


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


def harp_resources(*args):
    (container,) = harp_pod(helm_template(*args))["containers"]
    return container.get("resources")


@requires_helm
def test_harp_pod_requests_cpu_and_memory_and_limits_memory_only():
    resources = harp_resources()
    assert resources["requests"]["cpu"]
    assert resources["requests"]["memory"]
    assert resources["limits"]["memory"]
    assert "cpu" not in resources["limits"]


@requires_helm
def test_harp_resources_can_be_overridden():
    resources = harp_resources("--set", "resources.requests.cpu=2")
    assert resources["requests"]["cpu"] == 2


@requires_helm
def test_harp_resources_can_be_removed_with_null():
    assert not harp_resources("--set-json", "resources=null")


@requires_helm
def test_harp_memory_limit_alone_can_be_removed_with_null():
    resources = harp_resources("--set", "resources.limits.memory=null")
    assert not resources.get("limits")
    assert resources["requests"]["memory"]


def harp_config(*args):
    """HARP's configuration file as the chart's ConfigMap holds it."""
    (config,) = [m for m in of_kind(helm_template(*args), "ConfigMap") if "harp.yaml" in m["data"]]
    return yaml.safe_load(config["data"]["harp.yaml"])


def harp_proxy_settings(*args):
    return ProxySettings(**harp_config(*args).get("proxy", {}))


def helm_template_error(*args):
    command = ["helm", "template", "my-harp", str(CHART), "--namespace", "prod", *args]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0
    return result.stderr


# The schema refuses some values first: the template's own guards hold without it.
SCHEMA_ON_AND_OFF = pytest.mark.parametrize("schema", [[], ["--skip-schema-validation"]], ids=["schema", "no-schema"])

MIB = 1024 * 1024


@requires_helm
def test_rendered_configuration_keeps_harp_default_request_body_sizes():
    settings = harp_proxy_settings()
    assert (settings.max_request_body_size, settings.request_body_budget) == (32 * MIB, 128 * MIB)


@requires_helm
def test_default_memory_limit_is_512mi():
    assert harp_resources()["limits"]["memory"] == "512Mi"


@requires_helm
def test_default_memory_limit_holds_the_request_body_budget_with_200mib_headroom():
    limit = int(harp_resources()["limits"]["memory"].removesuffix("Mi")) * MIB
    assert harp_proxy_settings().request_body_budget + 200 * MIB <= limit


def budget(size):
    return ("--set", f"config.proxy.request_body_budget={size}")


@requires_helm
@pytest.mark.parametrize("memory", ["512Mi", "0.5Gi", "524288Ki", "536870912", "537M"])
def test_the_render_fails_when_the_memory_limit_cannot_hold_the_budget_and_200mi(memory):
    limit = ("--set-string", f"resources.limits.memory={memory}")
    assert harp_proxy_settings(*limit, *budget("312MiB")).request_body_budget == 312 * MIB
    error = helm_template_error(*limit, *budget("313MiB"))
    assert f"resources.limits.memory ({memory})" in error, error
    assert "config.proxy.request_body_budget (313MiB) plus 200Mi" in error, error


@requires_helm
def test_the_memory_limit_check_reads_harp_default_budget():
    error = helm_template_error("--set", "resources.limits.memory=327Mi")
    assert "HARP's default 128MiB" in error, error
    helm_template("--set", "resources.limits.memory=328Mi")


@requires_helm
def test_the_memory_limit_check_reads_a_numeric_limit():
    helm_template("--set", "resources.limits.memory=536870912", *budget("312MiB"))
    assert "resources.limits.memory" in helm_template_error(
        "--set", "resources.limits.memory=536870911", *budget("312MiB")
    )


@requires_helm
@pytest.mark.parametrize("args", [["--set", "resources.limits.memory=null"], ["--set-json", "resources=null"]])
def test_no_memory_limit_means_no_memory_check(args):
    assert harp_proxy_settings(*args, *budget("8GiB")).request_body_budget == 8 * 1024 * MIB


@requires_helm
@pytest.mark.parametrize(
    "size, bytes_",
    [("256MiB", 256 * MIB), ("256mib", 256 * MIB), ("268435456", 256 * MIB), ("0.25GiB", 256 * MIB), ("300MB", 300e6)],
)
def test_the_checks_read_harp_sizes(size, bytes_):
    """A cap of half the budget fits; one byte more does not."""
    limit = ("--set", "resources.limits.memory=1Gi")
    half = int(bytes_) // 2
    helm_template(*limit, *budget(size), "--set", f"config.proxy.max_request_body_size={half}")
    error = helm_template_error(*limit, *budget(size), "--set", f"config.proxy.max_request_body_size={half + 1}")
    assert "config.proxy.max_request_body_size" in error, error


@requires_helm
def test_the_render_fails_when_twice_the_proxy_cap_exceeds_the_budget():
    assert harp_proxy_settings("--set", "config.proxy.max_request_body_size=64MiB").max_request_body_size == 64 * MIB
    error = helm_template_error("--set", "config.proxy.max_request_body_size=65MiB")
    assert "twice config.proxy.max_request_body_size (65MiB)" in error, error
    assert "raise config.proxy.request_body_budget to at least 130MiB" in error, error
    assert "resources.limits.memory" in error, error


@requires_helm
def test_the_render_fails_when_twice_an_endpoint_cap_exceeds_the_budget():
    endpoints = [{"name": "httpbin", "port": 8080, "url": "http://127.0.0.1:4080/"}]
    endpoints.append({**endpoints[0], "name": "big", "port": 8081, "max_request_body_size": "100MiB"})
    error = helm_template_error("--set-json", f"config.proxy.endpoints={json.dumps(endpoints)}")
    assert "twice config.proxy.endpoints[1].max_request_body_size (100MiB)" in error, error
    endpoints[1]["max_request_body_size"] = "64MiB"
    helm_template("--set-json", f"config.proxy.endpoints={json.dumps(endpoints)}")


@requires_helm
def test_the_cap_check_reads_harp_default_cap_when_none_is_set():
    error = helm_template_error(*budget("63MiB"))
    assert "HARP's default 32MiB" in error, error
    helm_template(*budget("64MiB"))


@requires_helm
@pytest.mark.parametrize("where", ["config.proxy", "config.proxy.endpoints[0]"])
def test_an_unlimited_cap_passes_the_check_untranslated(where):
    endpoint = {"name": "httpbin", "port": 8080, "url": "http://127.0.0.1:4080/"}
    if where == "config.proxy":
        args = ("--set", "config.proxy.max_request_body_size=unlimited")
    else:
        endpoint["max_request_body_size"] = "unlimited"
        args = ()
    config = harp_config(*args, "--set-json", f"config.proxy.endpoints={json.dumps([endpoint])}")
    holder = config["proxy"] if where == "config.proxy" else config["proxy"]["endpoints"][0]
    assert holder["max_request_body_size"] == "unlimited"


@requires_helm
@pytest.mark.parametrize("spelling", ["UNLIMITED", "Unlimited", " unlimited "])
@pytest.mark.parametrize("where", ["config.proxy", "config.proxy.endpoints[0]"])
def test_unlimited_in_any_case_with_spaces_around_passes_the_check_as_harp_reads_it(where, spelling):
    endpoint = {"name": "httpbin", "port": 8080, "url": "http://127.0.0.1:4080/"}
    if where == "config.proxy":
        args = ("--set-json", f"config.proxy.max_request_body_size={json.dumps(spelling)}")
    else:
        endpoint["max_request_body_size"] = spelling
        args = ()
    settings = harp_proxy_settings(*args, "--set-json", f"config.proxy.endpoints={json.dumps([endpoint])}")
    holder = settings if where == "config.proxy" else settings.endpoints[0]
    assert holder.max_request_body_size == "unlimited"


@requires_helm
def test_a_null_endpoint_cap_passes_the_check():
    endpoint = {"name": "httpbin", "port": 8080, "max_request_body_size": None}
    (rendered,) = harp_config("--set-json", f"config.proxy.endpoints={json.dumps([endpoint])}")["proxy"]["endpoints"]
    assert rendered["max_request_body_size"] is None


@requires_helm
@pytest.mark.parametrize(
    "args, where",
    [
        (budget("lots"), "config.proxy.request_body_budget (lots)"),
        (budget("unlimited"), "config.proxy.request_body_budget (unlimited)"),
        (("--set", "config.proxy.max_request_body_size=big"), "config.proxy.max_request_body_size (big)"),
        (("--set", "resources.limits.memory=plenty"), "resources.limits.memory (plenty)"),
    ],
)
def test_an_unreadable_size_fails_the_render_naming_it(args, where):
    assert where in helm_template_error(*args)


@requires_helm
def test_upgrade_note_example_starts_and_holds_in_its_memory_limit():
    options = (
        "--set config.proxy.max_request_body_size=100MiB --set config.proxy.request_body_budget=256MiB "
        "--set resources.limits.memory=1Gi"
    )
    settings = harp_proxy_settings(*options.split())
    assert settings.max_request_body_size * 2 <= settings.request_body_budget
    assert settings.request_body_budget + 200 * MIB <= 1024**3
    assert options in " ".join((ROOT / "docs" / "operate" / "upgrading.rst").read_text().split())


@requires_helm
def test_harp_pod_gets_no_service_link_variables():
    assert harp_pod(helm_template())["enableServiceLinks"] is False


def test_artifact_hub_repository_metadata_is_pushed_on_release_tags_with_oras():
    steps = JOBS["publish-helm-chart"]["steps"]
    (install,) = steps_running("publish-helm-chart", "bin/install_oras")
    (push,) = steps_running("publish-helm-chart", "oras push")
    assert steps.index(install) < steps.index(push)
    assert "ghcr.io/msqd/charts/harp-proxy:artifacthub.io" in push["run"]
    assert "--config /dev/null:application/vnd.cncf.artifacthub.config.v1+yaml" in push["run"]
    assert "artifacthub-repo.yml:application/vnd.cncf.artifacthub.repository-metadata.layer.v1.yaml" in push["run"]
    assert (ROOT / push["working-directory"] / "artifacthub-repo.yml").is_file()
    assert JOBS["publish-helm-chart"]["permissions"] == PUBLISH_HELM_CHART_PERMISSIONS


def test_oras_is_installed_pinned_by_checksum_like_helm():
    script = (ROOT / "bin" / "install_oras").read_text()
    assert re.search(r'^ORAS_VERSION="\d+\.\d+\.\d+"$', script, re.MULTILINE)
    assert re.search(r'^ORAS_SHA256="[0-9a-f]{64}"', script, re.MULTILINE)
    assert "sha256sum --check --strict" in script


def steps_using(job, action):
    return [step for step in JOBS[job]["steps"] if step.get("uses", "").startswith(f"{action}@")]


def test_the_pushed_chart_digest_gets_a_provenance_attestation_in_the_registry():
    steps = JOBS["publish-helm-chart"]["steps"]
    (push,) = steps_running("publish-helm-chart", "helm push")
    assert "Digest: " in push["run"]
    assert 'echo "digest=$DIGEST" >> "$GITHUB_OUTPUT"' in push["run"]
    (attest,) = steps_using("publish-helm-chart", "actions/attest-build-provenance")
    assert attest["with"] == {
        "subject-name": "ghcr.io/msqd/charts/harp-proxy",
        "subject-digest": f"${{{{ steps.{push['id']}.outputs.digest }}}}",
        "push-to-registry": True,
    }
    assert steps.index(push) < steps.index(attest)
    assert all("${{" not in step.get("run", "") for step in steps)
    assert WORKFLOW["permissions"] == {}


def test_the_chart_attestation_runs_the_pinned_action_of_the_image_attestation():
    (chart,) = steps_using("publish-helm-chart", "actions/attest-build-provenance")
    (image,) = steps_using("build-docker-image-release", "actions/attest-build-provenance")
    assert chart["uses"] == image["uses"]
    assert re.fullmatch(r"actions/attest-build-provenance@[0-9a-f]{40}", chart["uses"])
    source = (ROOT / ".github" / "workflows" / "cicd.yml").read_text()
    assert re.search(rf"uses: {re.escape(chart['uses'])} # v\d+\.\d+\.\d+$", source, re.MULTILINE)


def test_the_chart_attestation_is_pushed_while_logged_in_to_the_registry():
    # The attestation reads the Docker credentials; helm and oras log out of the registry at the end of their step.
    steps = JOBS["publish-helm-chart"]["steps"]
    (login,) = steps_using("publish-helm-chart", "docker/login-action")
    (image_login,) = [
        step
        for step in steps_using("build-docker-image-release", "docker/login-action")
        if step["with"].get("registry") == "ghcr.io"
    ]
    assert login["uses"] == image_login["uses"]
    assert login["with"] == image_login["with"]
    (attest,) = steps_using("publish-helm-chart", "actions/attest-build-provenance")
    assert steps.index(login) < steps.index(attest)
    assert all("logout" not in step.get("run", "") for step in steps[steps.index(login) : steps.index(attest)])


def test_docs_say_how_to_verify_the_chart_attestation():
    command = "gh attestation verify oci://ghcr.io/msqd/charts/harp-proxy:"
    for doc in ("docs/start/helm.rst", "docs/contribute/release/helm.rst"):
        text = (ROOT / doc).read_text()
        assert command in text, doc
        assert "-R msqd/harp" in text.split(command, 1)[1].splitlines()[0], doc


def needed_by(job):
    """Every job `job` waits for, directly or not."""
    needs = JOBS[job].get("needs", [])
    needs = [needs] if isinstance(needs, str) else needs
    return set(needs).union(*(needed_by(need) for need in needs))


def test_a_release_tag_is_packaged_with_its_version_before_anything_is_published():
    (check,) = [
        step
        for step in steps_running("helm-chart", "bin/package_helm_chart")
        if step.get("if") == "github.ref_type == 'tag'"
    ]
    assert 'bin/package_helm_chart "$RELEASE_VERSION"' in check["run"]
    assert check["env"] == {"RELEASE_VERSION": "${{ github.ref_name }}"}
    assert "${{" not in check["run"]
    assert "helm-chart" in needed_by("publish-to-pypi")


def test_the_chart_ci_job_checks_the_packaged_listing():
    (check,) = steps_running("helm-chart", "helm show readme")
    assert "helm show chart" in check["run"]
    assert "bin/package_helm_chart" in check["run"]


CHART_METADATA = yaml.safe_load((CHART / "Chart.yaml").read_text())


def test_chart_has_an_icon_served_from_the_repository():
    prefix = "https://raw.githubusercontent.com/msqd/harp/main/"
    icon = CHART_METADATA["icon"]
    assert icon.startswith(prefix)
    assert (ROOT / icon.removeprefix(prefix)).is_file()


def test_chart_has_keywords_and_maintainers_without_email():
    assert "harp" in CHART_METADATA["keywords"]
    assert CHART_METADATA["maintainers"]
    for maintainer in CHART_METADATA["maintainers"]:
        assert set(maintainer) == {"name", "url"}


def test_chart_requires_the_kubernetes_versions_of_its_apis():
    # autoscaling/v2 needs 1.23, networking.k8s.io/v1 1.19.
    assert CHART_METADATA["kubeVersion"] == ">=1.23.0-0"
    templates = "".join(path.read_text() for path in (CHART / "templates").glob("*.yaml"))
    assert "autoscaling/v2" in templates
    assert "networking.k8s.io/v1\n" in templates


def test_chart_declares_its_license_and_links_for_artifact_hub():
    annotations = CHART_METADATA["annotations"]
    assert annotations["artifacthub.io/license"] == "LGPL-3.0-or-later"
    assert 'license = "LGPL-3.0-or-later"' in (ROOT / "pyproject.toml").read_text()
    links = {link["name"]: link["url"] for link in yaml.safe_load(annotations["artifacthub.io/links"])}
    assert set(links) == {"Documentation", "Source"}
    assert links["Documentation"].endswith("/start/helm.html")


def test_chart_annotations_are_the_last_block_the_packaging_appends_to():
    assert list(CHART_METADATA)[-1] == "annotations"


README = (CHART / "README.md").read_text()


def test_readme_links_the_artifact_hub_package_and_the_docs():
    badge = "https://img.shields.io/endpoint?url=https://artifacthub.io/badge/repository/harp"
    assert f"[![Artifact Hub]({badge})](https://artifacthub.io/packages/helm/harp/harp-proxy)" in README
    assert "https://docs.harp-project.net/en/stable/start/helm.html" in README
    assert "helm upgrade --install my-proxy oci://ghcr.io/msqd/charts/harp-proxy" in README


def test_published_chart_links_the_stable_docs():
    assert "/en/latest/" not in README
    assert "/en/stable/" in README
    links = {
        link["name"]: link["url"] for link in yaml.safe_load(CHART_METADATA["annotations"]["artifacthub.io/links"])
    }
    assert links["Documentation"] == "https://docs.harp-project.net/en/stable/start/helm.html"


#: Values the chart reads with HARP's own default when values.yaml leaves them out.
HARP_DEFAULTS = {"config.dashboard.port": 4080}


def readme_values():
    return set(re.findall(r"^\| `([\w.]+)`", README, re.MULTILINE))


def test_readme_values_exist_in_the_chart():
    named = readme_values()
    assert {"image.repository", "config.dashboard.port", "postgresql.enabled", "securityContext"} <= named
    for path in named - set(HARP_DEFAULTS):
        node = VALUES
        for key in path.split("."):
            assert key in node, path
            node = node[key]


def test_readme_lists_every_value_of_the_chart():
    assert {path.split(".")[0] for path in readme_values()} == set(VALUES)


def test_readme_states_the_defaults_of_the_chart():
    assert VALUES["podSecurityContext"]["runAsUser"] == VALUES["podSecurityContext"]["runAsGroup"] == 1000
    assert "uid and gid 1000" in README
    assert VALUES["securityContext"]["readOnlyRootFilesystem"] is True
    assert re.search(r"^\| `config.dashboard.port` +\| `4080` ", README, re.MULTILINE)
    assert [(endpoint["name"], endpoint["port"]) for endpoint in VALUES["config"]["proxy"]["endpoints"]] == [
        ("httpbin", 8080)
    ]


def helm_show(what):
    result = subprocess.run(["helm", "show", what, str(CHART)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


@requires_helm
def test_helm_shows_the_listing_of_the_chart():
    chart = yaml.safe_load(helm_show("chart"))
    assert chart["icon"] == CHART_METADATA["icon"]
    assert chart["kubeVersion"] == CHART_METADATA["kubeVersion"]
    assert "artifacthub.io/license" in chart["annotations"]
    assert helm_show("readme").strip() == README.strip()


def pod_specs(manifests):
    """Every pod spec the chart renders: workloads' templates and bare pods (`helm test`)."""
    specs = [m["spec"]["template"]["spec"] for m in manifests if m["kind"] in ("Deployment", "StatefulSet")]
    return specs + [m["spec"] for m in manifests if m["kind"] == "Pod"]


@requires_helm
def test_no_rendered_pod_mounts_a_service_account_token():
    manifests, _ = helm_install_dry_run(*POSTGRESQL)
    specs = pod_specs(manifests)
    assert len(specs) == 3  # HARP, bundled PostgreSQL, helm test
    assert [spec["automountServiceAccountToken"] for spec in specs] == [False] * 3
    assert "kube-api-access" not in yaml.dump(manifests)


@requires_helm
def test_service_account_does_not_mount_a_token_by_default():
    assert rendered_kind("ServiceAccount")["automountServiceAccountToken"] is False


@requires_helm
def test_service_account_token_mount_is_overridable():
    values = ("--set", "serviceAccount.automountServiceAccountToken=true")
    assert rendered_kind("ServiceAccount", *values)["automountServiceAccountToken"] is True
    manifests, _ = helm_install_dry_run(*values)
    harp, test = [spec for spec in pod_specs(manifests)]
    assert harp["automountServiceAccountToken"] is True
    assert test["automountServiceAccountToken"] is True


NETWORK_POLICY = ["--set", "networkPolicy.enabled=true"]
DNS_PORTS = [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}]
EGRESS_RESTRICTED = ["--set", "networkPolicy.egress.restrict=true"]


def network_policies(*args):
    """The rendered NetworkPolicies, by their `component` label (`harp` or `database`)."""
    policies = of_kind(helm_template(*args), "NetworkPolicy")
    return {policy["metadata"]["labels"].get("app.kubernetes.io/component", "harp"): policy for policy in policies}


@requires_helm
def test_no_network_policy_by_default():
    assert of_kind(helm_template(*POSTGRESQL), "NetworkPolicy") == []


@requires_helm
def test_network_policy_selects_the_harp_pod_and_isolates_its_ingress():
    policy = network_policies(*NETWORK_POLICY)["harp"]["spec"]
    assert policy["podSelector"] == {
        "matchLabels": {"app.kubernetes.io/name": "harp-proxy", "app.kubernetes.io/instance": "my-harp"}
    }
    assert policy["policyTypes"] == ["Ingress"]


@requires_helm
def test_network_policy_ingress_is_limited_to_the_dashboard_and_proxy_ports():
    (rule,) = network_policies(*NETWORK_POLICY)["harp"]["spec"]["ingress"]
    assert rule["ports"] == [{"protocol": "TCP", "port": "http"}, {"protocol": "TCP", "port": "httpbin"}]
    assert "from" not in rule  # no peers configured: any source


@requires_helm
def test_network_policy_ingress_ports_follow_the_endpoints():
    endpoints = '[{"name":"a","port":9000},{"name":"b","port":"9001"}]'
    values = ("--set-json", f"config.proxy.endpoints={endpoints}")
    (rule,) = network_policies(*NETWORK_POLICY, *values)["harp"]["spec"]["ingress"]
    assert [port["port"] for port in rule["ports"]] == ["http", "a", "b"]


@requires_helm
def test_network_policy_ingress_peers_are_configurable():
    peers = [{"namespaceSelector": {"matchLabels": {"team": "apps"}}}, {"ipBlock": {"cidr": "10.0.0.0/8"}}]
    values = [*NETWORK_POLICY, "--set-json", f"networkPolicy.ingress.from={json.dumps(peers)}"]
    (rule,) = network_policies(*values)["harp"]["spec"]["ingress"]
    assert rule["from"][: len(peers)] == peers  # then the helm test pod


@requires_helm
def test_network_policy_leaves_egress_open_by_default():
    spec = network_policies(*NETWORK_POLICY, *POSTGRESQL)["harp"]["spec"]
    assert "egress" not in spec
    assert spec["policyTypes"] == ["Ingress"]


@requires_helm
def test_restricted_egress_always_allows_dns():
    spec = network_policies(*NETWORK_POLICY, *EGRESS_RESTRICTED)["harp"]["spec"]
    assert spec["policyTypes"] == ["Ingress", "Egress"]
    (dns,) = spec["egress"]
    assert dns == {"to": [{"namespaceSelector": {}}], "ports": DNS_PORTS}


@requires_helm
def test_restricted_egress_allows_the_configured_peers():
    peers = [{"ipBlock": {"cidr": "203.0.113.0/24"}}]
    values = [*NETWORK_POLICY, *EGRESS_RESTRICTED, "--set-json", f"networkPolicy.egress.to={json.dumps(peers)}"]
    dns, upstreams = network_policies(*values)["harp"]["spec"]["egress"]
    assert dns["ports"] == DNS_PORTS
    assert upstreams == {"to": peers}


@requires_helm
def test_restricted_egress_keeps_the_bundled_postgresql_reachable():
    policies = network_policies(*NETWORK_POLICY, *POSTGRESQL, *EGRESS_RESTRICTED)
    _, database = policies["harp"]["spec"]["egress"]
    assert database == {
        "to": [{"podSelector": policies["database"]["spec"]["podSelector"]}],
        "ports": [{"protocol": "TCP", "port": 5432}],
    }


@requires_helm
def test_bundled_postgresql_accepts_only_harp_on_5432():
    policies = network_policies(*NETWORK_POLICY, *POSTGRESQL)
    database = policies["database"]["spec"]
    assert database["policyTypes"] == ["Ingress"]
    assert database["podSelector"]["matchLabels"]["app.kubernetes.io/component"] == "database"
    (rule,) = database["ingress"]
    assert rule["from"] == [{"podSelector": policies["harp"]["spec"]["podSelector"]}]
    assert rule["ports"] == [{"protocol": "TCP", "port": 5432}]


@requires_helm
def test_no_database_policy_without_the_bundled_postgresql():
    assert list(network_policies(*NETWORK_POLICY)) == ["harp"]


def without_network_policy_values(tmp_path):
    """A copy of the chart whose values.yaml lacks the `networkPolicy` block."""
    chart = tmp_path / "chart"
    shutil.copytree(CHART, chart)
    kept, skipping = [], False
    for line in (chart / "values.yaml").read_text().splitlines():
        if line.startswith("networkPolicy:"):
            skipping = True
        elif line and not line.startswith((" ", "#")):
            skipping = False
        if not skipping:
            kept.append(line)
    (chart / "values.yaml").write_text("\n".join(kept) + "\n")
    return chart


def helm_template_chart(chart, *args):
    result = subprocess.run(["helm", "template", "my-harp", str(chart), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return [manifest for manifest in yaml.safe_load_all(result.stdout) if manifest]


@requires_helm
def test_network_policy_missing_from_the_values_renders_no_policy(tmp_path):
    chart = without_network_policy_values(tmp_path)
    assert of_kind(helm_template_chart(chart), "NetworkPolicy") == []


@requires_helm
@pytest.mark.parametrize("restrict", [False, True])
def test_network_policy_missing_from_the_values_renders_when_enabled(tmp_path, restrict):
    chart = without_network_policy_values(tmp_path)
    args = [*NETWORK_POLICY, *(EGRESS_RESTRICTED if restrict else [])]
    (policy,) = of_kind(helm_template_chart(chart, *args), "NetworkPolicy")
    assert policy["spec"]["policyTypes"] == (["Ingress", "Egress"] if restrict else ["Ingress"])
    if restrict:
        assert policy["spec"]["egress"][0] == {"to": [{"namespaceSelector": {}}], "ports": DNS_PORTS}


def helm_test_pod(*args):
    (pod,) = [m for m in helm_template(*args, "--show-only", "templates/tests/test-connection.yaml")]
    return pod


def selects(selector, labels):
    return all(labels.get(key) == value for key, value in selector["matchLabels"].items())


@requires_helm
def test_helm_test_pod_is_not_selected_by_the_harp_policy():
    policy = network_policies(*NETWORK_POLICY, *EGRESS_RESTRICTED)["harp"]["spec"]
    labels = helm_test_pod(*NETWORK_POLICY, *EGRESS_RESTRICTED)["metadata"]["labels"]
    assert not selects(policy["podSelector"], labels)
    assert labels["app.kubernetes.io/component"] == "test"


@requires_helm
def test_helm_test_pod_is_let_in_by_the_ingress_peers():
    peers = [{"ipBlock": {"cidr": "10.0.0.0/8"}}]
    values = [*NETWORK_POLICY, "--set-json", f"networkPolicy.ingress.from={json.dumps(peers)}"]
    (rule,) = network_policies(*values)["harp"]["spec"]["ingress"]
    labels = helm_test_pod(*values)["metadata"]["labels"]
    assert rule["from"][: len(peers)] == peers
    (test_peer,) = [peer for peer in rule["from"] if "podSelector" in peer]
    assert selects(test_peer["podSelector"], labels)
    assert test_peer["podSelector"]["matchLabels"].get("app.kubernetes.io/component") == "test"


@requires_helm
def test_helm_test_peer_is_not_added_when_any_source_is_allowed():
    (rule,) = network_policies(*NETWORK_POLICY)["harp"]["spec"]["ingress"]
    assert "from" not in rule


@requires_helm
def test_restricted_egress_dns_peers_default_to_the_in_cluster_rule():
    assert yaml.safe_load(helm_show("values"))["networkPolicy"]["egress"]["dns"]["to"] == [{"namespaceSelector": {}}]


@requires_helm
def test_restricted_egress_dns_peers_are_configurable():
    peers = [{"ipBlock": {"cidr": "169.254.20.10/32"}}, {"ipBlock": {"cidr": "8.8.8.8/32"}}]
    values = [*NETWORK_POLICY, *EGRESS_RESTRICTED, "--set-json", f"networkPolicy.egress.dns.to={json.dumps(peers)}"]
    dns = network_policies(*values)["harp"]["spec"]["egress"][0]
    assert dns == {"to": peers, "ports": DNS_PORTS}


@requires_helm
def test_restricted_egress_dns_peers_missing_from_the_values_keep_the_in_cluster_rule(tmp_path):
    chart = without_network_policy_values(tmp_path)
    (policy,) = of_kind(helm_template_chart(chart, *NETWORK_POLICY, *EGRESS_RESTRICTED), "NetworkPolicy")
    assert policy["spec"]["egress"][0]["to"] == [{"namespaceSelector": {}}]


def test_docs_say_what_the_dns_egress_rule_renders():
    docs = (ROOT / "docs/start/helm.rst").read_text()
    assert "networkPolicy.egress.dns.to" in docs
    assert "always allowed" not in docs


SCHEMA_ERROR = "values don't meet the specifications of the schema"


def schema_refusal(*args):
    """The schema's complaint about the given values: rendering fails before any template runs."""
    error = helm_template_error(*args)
    assert SCHEMA_ERROR in error, error
    return error


def lint(*args):
    return subprocess.run(["helm", "lint", "--strict", str(CHART), *args], capture_output=True, text=True)


@requires_helm
def test_default_values_pass_the_schema_lint():
    result = lint()
    assert result.returncode == 0, result.stdout + result.stderr


DIGEST = "sha256:" + "ab" * 32


def harp_image(*args):
    (deployment,) = of_kind(helm_template(*args), "Deployment")
    (container,) = [c for c in deployment["spec"]["template"]["spec"]["containers"] if c["name"] == "harp-proxy"]
    return container["image"]


@requires_helm
def test_the_image_is_pinned_by_digest_when_one_is_given():
    assert harp_image("--set", f"image.digest={DIGEST}") == f"makersquad/harp-proxy:unstable@{DIGEST}"
    assert harp_image("--set", "image.tag=1.2.3", "--set", f"image.digest={DIGEST}") == (
        f"makersquad/harp-proxy:1.2.3@{DIGEST}"
    )


@requires_helm
@pytest.mark.parametrize("args", [[], ["--set-string", "image.digest="]], ids=["default", "empty"])
def test_the_image_is_tag_only_without_a_digest(args):
    assert harp_image(*args) == "makersquad/harp-proxy:unstable"


@requires_helm
@pytest.mark.parametrize("digest", ["latest", "sha256:abc", "sha256:" + "AB" * 32, "sha512:" + "ab" * 32])
def test_the_schema_refuses_a_malformed_image_digest(digest):
    assert "'/image/digest'" in schema_refusal("--set", f"image.digest={digest}")


@requires_helm
def test_an_unknown_top_level_value_fails_lint_and_rendering():
    assert "'replicaCont'" in schema_refusal("--set", "replicaCont=2")
    result = lint("--set", "replicaCont=2")
    assert result.returncode != 0
    assert SCHEMA_ERROR in result.stdout + result.stderr


@requires_helm
@pytest.mark.parametrize(
    "args, where",
    [
        # Typos, at every level.
        (["--set", "ingress.enable=true"], "'/ingress'"),
        (["--set", "configSecrets=x"], "'configSecrets'"),
        (["--set", "container.commands[0]=x"], "'/container'"),
        (["--set", "services.httpbin.nam=x"], "'/services/httpbin'"),
        (["--set", "networkPolicy.egress.restricted=true"], "'/networkPolicy/egress'"),
        ([*POSTGRESQL, "--set", "postgresql.persistance.size=1Gi"], "'/postgresql'"),
        # Enums.
        (["--set", "service.type=Ingress"], "'/service/type'"),
        (["--set", "ingress.hosts[0].paths[0].pathType=Regex"], "'/ingress/hosts/0/paths/0/pathType'"),
        (["--set", "image.pullPolicy=Sometimes"], "'/image/pullPolicy'"),
        ([*POSTGRESQL, "--set", "postgresql.image.pullPolicy=Sometimes"], "'/postgresql/image/pullPolicy'"),
        (["--set", "services.httpbin.type=ExternalName"], "'/services/httpbin/type'"),
        # Types.
        (["--set", "replicaCount=two"], "'/replicaCount'"),
        (["--set", "config.dashboard.port=http"], "'/config/dashboard/port'"),
        (["--set", "config.proxy.endpoints[0].port=http"], "'/config/proxy/endpoints/0/port'"),
        (["--set", "config.proxy.endpoints[0].name=Not_A_Port_Name"], "'/config/proxy/endpoints/0/name'"),
        (["--set-json", 'config.proxy.endpoints=[{"name": "noport"}]'], "'/config/proxy/endpoints/0'"),
        (["--set-json", "config.proxy=[]"], "'/config/proxy'"),
        (
            ["--set-string", "serviceAccount.automountServiceAccountToken="],
            "'/serviceAccount/automountServiceAccountToken'",
        ),
        (["--set", "networkPolicy.egress.dns.to=[]"], "'/networkPolicy/egress/dns/to'"),
        (["--set-json", 'container.env={"HARP_FOO": {"value": "bar"}}'], "'/container/env/HARP_FOO'"),
        # The bundled PostgreSQL's credentials go into a URL and a shell command.
        ([*POSTGRESQL, "--set", "postgresql.auth.username=o'hara"], "'/postgresql/auth/username'"),
    ],
)
def test_the_schema_refuses_a_bad_value(args, where):
    assert where in schema_refusal(*args)


@requires_helm
@pytest.mark.parametrize("prefix", ["", "postgresql."])
@pytest.mark.parametrize(
    "option, value",
    [
        ("--set", "podSecurityContext.runAsNonRoot=null"),
        ("--set", "podSecurityContext.runAsNonRoot=false"),
        ("--set", "podSecurityContext.runAsUser=0"),
        ("--set", "podSecurityContext.seccompProfile=null"),
        ("--set", "podSecurityContext.seccompProfile.type=Unconfined"),
        ("--set-json", "podSecurityContext=null"),
        ("--set", "securityContext.allowPrivilegeEscalation=null"),
        ("--set", "securityContext.allowPrivilegeEscalation=true"),
        ("--set", "securityContext.privileged=true"),
        ("--set", "securityContext.runAsNonRoot=false"),
        ("--set", "securityContext.runAsUser=0"),
        ("--set", "securityContext.seccompProfile.type=Unconfined"),
        ("--set-json", 'securityContext.capabilities.drop=["NET_RAW"]'),
        ("--set-json", 'securityContext.capabilities.add=["NET_ADMIN"]'),
        ("--set-json", "securityContext.capabilities=null"),
        ("--set-json", "securityContext=null"),
    ],
)
def test_the_schema_refuses_a_weakened_security_context(prefix, option, value):
    error = schema_refusal(*POSTGRESQL, option, prefix + value)
    path = "/" + (prefix + value.split("=")[0]).replace(".", "/")
    parent, removed = path.rsplit("/", 1)
    assert f"at '{path}" in error or (f"at '{parent}'" in error and f"'{removed}'" in error), error


@requires_helm
def test_the_security_contexts_accept_what_the_restricted_profile_allows():
    helm_template(
        *POSTGRESQL,
        *("--set", "podSecurityContext.runAsUser=2000"),
        *("--set", "podSecurityContext.seccompProfile.type=Localhost"),
        *("--set", "podSecurityContext.seccompProfile.localhostProfile=profiles/harp.json"),
        *("--set-json", 'securityContext.capabilities.add=["NET_BIND_SERVICE"]'),
        *("--set", "securityContext.readOnlyRootFilesystem=false"),
        *("--set", "postgresql.securityContext.runAsNonRoot=true"),
    )


#: A harp.yaml as a user writes it: endpoints with their own caps, sizes including `unlimited`, storage, dashboard.
HARP_YAML = {
    "proxy": {
        "endpoints": [
            {"name": "api", "port": 8080, "url": "https://api.example.com/", "max_request_body_size": "unlimited"},
            {
                "name": "upload",
                "port": 8081,
                "remote": {"endpoints": [{"url": "https://upload.example.com/"}]},
                "max_request_body_size": "64MiB",
            },
        ],
        "max_request_body_size": "16MiB",
        "request_body_budget": "256MiB",
        "max_recorded_body_size": "1MiB",
    },
    "storage": {"url": "sqlite+aiosqlite:///:memory:", "migrate": True},
    "dashboard": {
        "port": 4090,
        "auth": {"type": "basic", "algorithm": "pbkdf2_sha256", "users": {"admin": {"password": "<hash>"}}},
    },
}


def values_file(tmp_path, values):
    path = tmp_path / "values.yaml"
    path.write_text(yaml.safe_dump(values))
    return ("--values", str(path))


@requires_helm
def test_a_harp_yaml_pasted_under_config_reaches_the_config_map_unchanged(tmp_path):
    assert harp_config(*values_file(tmp_path, {"config": HARP_YAML})) == HARP_YAML


@requires_helm
def test_the_kubernetes_resources_follow_the_pasted_harp_yaml(tmp_path):
    manifests, notes = helm_install_dry_run(*values_file(tmp_path, {"config": HARP_YAML}))
    services = {m["metadata"]["name"]: m["spec"] for m in of_kind(manifests, "Service")}
    assert services[f"{FULLNAME}-dashboard"]["ports"] == [
        {"port": 4090, "targetPort": "http", "protocol": "TCP", "name": "http"}
    ]
    assert services[f"{FULLNAME}-api"]["ports"] == [{"port": 80, "targetPort": "api", "protocol": "TCP", "name": "api"}]
    assert services[f"{FULLNAME}-upload"]["ports"][0]["targetPort"] == "upload"
    (harp,) = harp_pod(manifests)["containers"]
    assert [(port["name"], port["containerPort"]) for port in harp["ports"]] == [
        ("http", 4090),
        ("api", 8080),
        ("upload", 8081),
    ]
    assert f"port-forward svc/{FULLNAME}-api 8080:80" in notes
    assert f"port-forward svc/{FULLNAME}-upload 8081:80" in notes


@requires_helm
def test_the_dashboard_port_is_read_from_the_config():
    manifests, notes = helm_install_dry_run("--set", "config.dashboard.port=4090", "--set", "ingress.enabled=true")
    (harp,) = harp_pod(manifests)["containers"]
    assert {"name": "http", "containerPort": 4090, "protocol": "TCP"} in harp["ports"]
    assert harp["livenessProbe"]["httpGet"]["port"] == harp["readinessProbe"]["httpGet"]["port"] == "http"
    (dashboard,) = [m for m in of_kind(manifests, "Service") if m["metadata"]["name"] == f"{FULLNAME}-dashboard"]
    assert dashboard["spec"]["ports"][0]["port"] == 4090
    (test,) = of_kind(manifests, "Pod")
    assert test["spec"]["containers"][0]["args"] == ["--spider", f"{FULLNAME}-dashboard:4090/healthz"]
    (ingress,) = of_kind(manifests, "Ingress")
    (path,) = ingress["spec"]["rules"][0]["http"]["paths"]
    assert path["backend"]["service"] == {"name": f"{FULLNAME}-dashboard", "port": {"number": 4090}}
    _, notes = helm_install_dry_run("--set", "config.dashboard.port=4090")
    assert f"port-forward svc/{FULLNAME}-dashboard 4090:4090" in notes
    assert "Open the dashboard (port 4090)" in notes
    (rule,) = network_policies(*NETWORK_POLICY, "--set", "config.dashboard.port=4090")["harp"]["spec"]["ingress"]
    assert rule["ports"][0] == {"protocol": "TCP", "port": "http"}


@requires_helm
def test_a_dashboard_port_given_as_a_string_is_read_as_a_number():
    (harp,) = harp_pod(helm_template("--set-string", "config.dashboard.port=4090"))["containers"]
    assert harp["ports"][0] == {"name": "http", "containerPort": 4090, "protocol": "TCP"}


@requires_helm
def test_services_set_the_name_type_and_annotations_of_an_endpoint_service():
    manifests, notes = helm_install_dry_run(
        *("--set", "services.httpbin.name=httpbin"),
        *("--set", "services.httpbin.type=NodePort"),
        *("--set", "services.httpbin.annotations.team=apps"),
    )
    (service,) = [m for m in of_kind(manifests, "Service") if m["metadata"]["name"] == "httpbin"]
    assert service["spec"]["type"] == "NodePort"
    assert service["metadata"]["annotations"] == {"team": "apps"}
    assert "port-forward svc/httpbin 8080:80" in notes


@requires_helm
def test_an_endpoint_service_is_a_cluster_ip_without_annotations_by_default():
    (service,) = [m for m in of_kind(helm_template(), "Service") if m["metadata"]["name"] == f"{FULLNAME}-httpbin"]
    assert service["spec"]["type"] == "ClusterIP"
    assert "annotations" not in service["metadata"]


@requires_helm
@SCHEMA_ON_AND_OFF
def test_a_service_naming_no_endpoint_fails_the_render(schema):
    error = helm_template_error(*schema, "--set", "services.htpbin.type=NodePort")
    assert "services.htpbin matches no endpoint of config.proxy.endpoints (httpbin)" in error, error


@requires_helm
def test_an_endpoint_without_port_fails_the_render_when_the_schema_is_skipped():
    error = helm_template_error(
        "--skip-schema-validation", "--set-json", 'config.proxy.endpoints=[{"name": "noport", "url": "http://a/"}]'
    )
    assert "config.proxy.endpoints[0] (noport) has no port" in error, error


@requires_helm
@SCHEMA_ON_AND_OFF
def test_an_endpoint_without_name_fails_the_render(schema):
    error = helm_template_error(*schema, "--set-json", 'config.proxy.endpoints=[{"port": 8080}]')
    where = "'/config/proxy/endpoints/0': missing property 'name'" if schema == [] else "config.proxy.endpoints[0]"
    assert where in error, error


@requires_helm
@SCHEMA_ON_AND_OFF
def test_two_endpoints_on_the_same_port_fail_the_render(schema):
    endpoints = '[{"name": "a", "port": 8080}, {"name": "b", "port": "8080"}]'
    error = helm_template_error(*schema, "--set-json", f"config.proxy.endpoints={endpoints}")
    assert "config.proxy.endpoints[1] (b) listens on port 8080, as a does" in error, error


@requires_helm
@SCHEMA_ON_AND_OFF
def test_an_endpoint_on_the_dashboard_port_fails_the_render(schema):
    error = helm_template_error(*schema, "--set-json", 'config.proxy.endpoints=[{"name": "httpbin", "port": 4080}]')
    assert "config.proxy.endpoints[0] (httpbin) listens on port 4080, as the dashboard does" in error, error


DISABLED_DASHBOARD = {
    "config": ["--set", "config.dashboard.enabled=false"],
    "argument": ["--set-json", 'container.arguments=["--disable", "dashboard"]'],
    "joined-argument": ["--set-json", 'container.arguments=["--disable=dashboard"]'],
}


@requires_helm
@pytest.mark.parametrize("how", DISABLED_DASHBOARD)
def test_a_disabled_dashboard_fails_the_render(how):
    error = helm_template_error(*DISABLED_DASHBOARD[how])
    assert "the chart needs the dashboard" in error, error


@requires_helm
def test_disabling_another_application_renders():
    (harp,) = harp_pod(helm_template("--set-json", 'container.arguments=["--disable", "telemetry"]'))["containers"]
    assert harp["command"][-2:] == ["--disable", "telemetry"]


@requires_helm
def test_a_null_config_renders_the_dashboard_alone_with_harp_defaults():
    manifests, notes = helm_install_dry_run("--set-json", "config=null")
    (config_map,) = of_kind(manifests, "ConfigMap")
    assert yaml.safe_load(config_map["data"]["harp.yaml"]) == {}
    assert [m["metadata"]["name"] for m in of_kind(manifests, "Service")] == [f"{FULLNAME}-dashboard"]
    (harp,) = harp_pod(manifests)["containers"]
    assert harp["ports"] == [{"name": "http", "containerPort": 4080, "protocol": "TCP"}]
    assert "Reach the proxied endpoints" not in notes


@requires_helm
@pytest.mark.parametrize("endpoints", ["[]", "null"])
def test_no_endpoint_renders_no_endpoint_service(endpoints):
    manifests = helm_template("--set-json", f"config.proxy.endpoints={endpoints}")
    assert [m["metadata"]["name"] for m in of_kind(manifests, "Service")] == [f"{FULLNAME}-dashboard"]


@requires_helm
def test_an_empty_config_keeps_the_default_endpoint():
    # Helm merges maps with the chart's defaults: `config: {}` changes nothing, `config.proxy.endpoints: []` empties.
    assert [endpoint["name"] for endpoint in harp_config("--set-json", "config={}")["proxy"]["endpoints"]] == [
        "httpbin"
    ]


@requires_helm
def test_endpoints_given_only_in_the_settings_secret_get_no_service(tmp_path, monkeypatch):
    manifests = helm_template(*SETTINGS_SECRET, "--set-json", "config.proxy.endpoints=[]")
    assert [m["metadata"]["name"] for m in of_kind(manifests, "Service")] == [f"{FULLNAME}-dashboard"]
    (harp,) = harp_pod(manifests)["containers"]
    assert [port["name"] for port in harp["ports"]] == ["http"]
    secret = {"proxy": {"endpoints": [{"name": "hidden", "port": 9000, "url": "http://127.0.0.1:4080/"}]}}
    settings = configuration_from_the_pod(manifests, secret, tmp_path, monkeypatch)
    assert [endpoint.name for endpoint in settings["proxy"].endpoints] == ["hidden"]


@requires_helm
def test_the_bundled_postgresql_url_goes_through_the_environment_not_the_config():
    manifests = helm_template(*POSTGRESQL)
    (harp,) = harp_pod(manifests)["containers"]
    assert environment(harp)["HARP_STORAGE__URL"]["value"].startswith(
        "postgresql+asyncpg://harp:$(POSTGRESQL_PASSWORD)@"
    )
    (config_map,) = of_kind(manifests, "ConfigMap")
    assert "storage" not in yaml.safe_load(config_map["data"]["harp.yaml"])
    assert "POSTGRESQL_PASSWORD" not in config_map["data"]["harp.yaml"]


#: Each value removed in 0.15, a value setting it, and where it moved.
REMOVED_VALUES = {
    "endpoints": (
        ["--set-json", 'endpoints=[{"name": "a", "port": "8080"}]'],
        "config.proxy.endpoints (serviceName: services.<endpoint name>.name)",
    ),
    "harp.settings": (["--set", "harp.settings.storage.url=sqlite://"], "config"),
    "settings": (["--set", "settings.storage.url=sqlite://"], "config"),
    "harp.container": (["--set", "harp.container.env.HARP_FOO=bar"], "container"),
    "service.port": (["--set", "service.port=4080"], "config.dashboard.port"),
}

#: Each value only a development version of 0.15 had, a value setting it, and where it moved.
DEVELOPMENT_VALUES = {
    "maxRequestBodySize": (["--set", "maxRequestBodySize=32MiB"], "config.proxy.max_request_body_size"),
    "requestBodyBudget": (["--set", "requestBodyBudget=128MiB"], "config.proxy.request_body_budget"),
    "harp.existingSecret": (["--set", "harp.existingSecret=harp-settings"], "configSecret"),
}


def error_lines(error):
    """The lines of a render error, one per refused value."""
    return [line.strip() for line in error.splitlines()]


@requires_helm
@SCHEMA_ON_AND_OFF
@pytest.mark.parametrize("key", REMOVED_VALUES)
def test_a_removed_value_fails_the_render_naming_its_new_place(key, schema):
    args, where = REMOVED_VALUES[key]
    error = helm_template_error(*schema, *args)
    assert f"{key} was removed in 0.15: use {where}" in error_lines(error), error


@requires_helm
@SCHEMA_ON_AND_OFF
@pytest.mark.parametrize("key", DEVELOPMENT_VALUES)
def test_a_development_value_of_0_15_fails_the_render_naming_its_new_place(key, schema):
    args, where = DEVELOPMENT_VALUES[key]
    error = helm_template_error(*schema, *args)
    assert f"{key} was a development value of 0.15: use {where}" in error_lines(error), error


@requires_helm
def test_an_unknown_key_under_the_removed_harp_value_is_refused():
    error = helm_template_error("--set", "harp.other=x")
    assert "harp was removed in 0.15" in error, error


@requires_helm
@pytest.mark.parametrize("settings", [False, True], ids=["defaults", "settings-alias"])
def test_an_upgrade_reusing_the_values_of_0_14_1_fails_naming_every_moved_value(tmp_path, settings):
    # `helm upgrade --reuse-values` renders the new templates with the old release's values as the chart's defaults.
    old = yaml.safe_load(
        subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{CHART_0_14_1_COMMIT}:misc/helm/charts/harp-proxy/values.yaml"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    values = {key: value for key, value in VALUES.items() if key not in ("config", "container")}
    values.update(harp=old["harp"], endpoints=old["endpoints"], service=old["service"])
    moved = ["endpoints", "harp.settings", "harp.container", "service.port"]
    if settings:
        # The undeclared alias of 0.14, set only by the user: no default of the 0.14.1 chart holds it.
        values["settings"] = {"storage": {"url": "sqlite+aiosqlite:///:memory:"}}
        moved.append("settings")
    chart = tmp_path / "chart"
    shutil.copytree(CHART, chart)
    (chart / "values.yaml").write_text(yaml.safe_dump(values))
    result = subprocess.run(["helm", "template", "my-harp", str(chart)], capture_output=True, text=True)
    assert result.returncode != 0
    refused = [line.split(" was removed in 0.15")[0] for line in error_lines(result.stderr) if "was removed" in line]
    assert sorted(refused) == sorted(moved), result.stderr


# The 0.14.1 release.
CHART_0_14_1_COMMIT = "6f8b078344cb6dd99d41595349d762f949a5e4e9"

#: What a top-level key reaching the whole `proxy` block would set, were it kept.
EVIL_ENDPOINT = {"name": "evil", "port": 9999, "url": "http://evil.example/"}
OVERRIDING_PROXY_KEYS = {"max_request_body_size": None, "request_body_budget": "8GiB", "endpoints": [EVIL_ENDPOINT]}

#: Top-level keys of `config` outside the allowlist, each with a value that would override a proxy key were it kept.
#: HARP's configuration builder (`apply_key_value`) strips `_:.` from both ends of a top-level key, then splits on the
#: first of `:`, `__`, `.` found; HARP's YAML loader applies a `<<` merge key.
REFUSED_TOP_LEVEL_SETTINGS = {
    "proxy.endpoints": [EVIL_ENDPOINT],
    "proxy.endpoints.0": {"port": 9999},
    "proxy.endpoints.0.port": 9999,
    "proxy.max_request_body_size": None,
    "proxy.request_body_budget": "8GiB",
    "proxy:endpoints": [EVIL_ENDPOINT],
    "proxy:max_request_body_size": None,
    "proxy__request_body_budget": "8GiB",
    "proxy__endpoints__0": {"port": 9999},
    ".proxy.request_body_budget": "8GiB",
    "_proxy.max_request_body_size": None,
    "proxy.request_body_budget.": "8GiB",
    "proxy.request_body_budget_": "8GiB",
    "proxy.request_body_budget_:": "8GiB",
    "proxy.max_request_body_size._": None,
    "proxy:max_request_body_size:_.": None,
    "proxy.": OVERRIDING_PROXY_KEYS,
    ".proxy": OVERRIDING_PROXY_KEYS,
    "proxy:": OVERRIDING_PROXY_KEYS,
    "proxy_": OVERRIDING_PROXY_KEYS,
    "_proxy": OVERRIDING_PROXY_KEYS,
    "proxy__": OVERRIDING_PROXY_KEYS,
    "<<": {
        "proxy.max_request_body_size": None,
        "proxy.request_body_budget": "8GiB",
        "proxy.endpoints": [EVIL_ENDPOINT],
    },
    "proxy.max_recorded_body_size": "1MiB",
}


#: The keys allowed in `config` and `config.proxy`.
PLAIN_KEY = "^[a-z][a-z0-9]*(_[a-z0-9]+)*$"


def top_level_settings(key):
    return ("--set-json", "config=" + json.dumps({key: REFUSED_TOP_LEVEL_SETTINGS[key], "other": "kept"}))


@requires_helm
@pytest.mark.parametrize("key", REFUSED_TOP_LEVEL_SETTINGS)
def test_the_schema_refuses_a_top_level_config_key_that_is_not_a_plain_identifier(key):
    error = schema_refusal(*top_level_settings(key))
    assert f"'{key}' does not match pattern '{PLAIN_KEY}'" in error, error


@requires_helm
@pytest.mark.parametrize("key", REFUSED_TOP_LEVEL_SETTINGS)
def test_a_top_level_config_key_that_is_not_a_plain_identifier_fails_the_render_when_the_schema_is_skipped(key):
    error = helm_template_error("--skip-schema-validation", *top_level_settings(key))
    assert f"config: the key {json.dumps(key)} is not a plain identifier" in error, error


@requires_helm
@SCHEMA_ON_AND_OFF
def test_a_plain_identifier_at_the_top_of_the_config_reaches_harp(schema, tmp_path, monkeypatch):
    values = ("--set-json", 'config={"storage": {"url": "sqlite+aiosqlite:///:memory:"}}')
    settings = configuration_from_the_pod(helm_template(*schema, *SETTINGS_SECRET, *values), {}, tmp_path, monkeypatch)
    assert str(settings["storage"].url) == "sqlite+aiosqlite:///:memory:"


#: Keys of `config.proxy` outside the allowlist: a `<<` merge key fills the keys the config leaves out.
REFUSED_PROXY_SETTINGS = {
    "<<": {"max_request_body_size": None, "request_body_budget": "8GiB", "endpoints": [EVIL_ENDPOINT]},
    "max_request_body_size.": None,
}


def proxy_settings(key):
    return ("--set-json", "config.proxy=" + json.dumps({key: REFUSED_PROXY_SETTINGS[key]}))


@requires_helm
@pytest.mark.parametrize("key", REFUSED_PROXY_SETTINGS)
def test_the_schema_refuses_a_proxy_config_key_that_is_not_a_plain_identifier(key):
    error = schema_refusal(*proxy_settings(key))
    assert f"'{key}' does not match pattern '{PLAIN_KEY}'" in error, error


@requires_helm
@pytest.mark.parametrize("key", REFUSED_PROXY_SETTINGS)
def test_a_proxy_config_key_that_is_not_a_plain_identifier_fails_the_render_when_the_schema_is_skipped(key):
    error = helm_template_error("--skip-schema-validation", *proxy_settings(key))
    assert f"config.proxy: the key {json.dumps(key)} is not a plain identifier" in error, error


#: A `<<` merge key below `config` and `config.proxy`, where HARP's YAML loader would merge it, by the mapping
#: holding it.
NESTED_MERGE_KEYS = {
    "config.dashboard": {"dashboard": {"<<": {"port": 5000}}},
    "config.storage": {"storage": {"<<": {"url": "sqlite+aiosqlite:///:memory:"}}},
    "config.proxy.endpoints[0]": {"proxy": {"endpoints": [{"name": "httpbin", "port": 8080, "<<": {"port": 9999}}]}},
    "config.proxy.endpoints[0].remote.endpoints[0]": {
        "proxy": {
            "endpoints": [
                {
                    "name": "httpbin",
                    "port": 8080,
                    "remote": {"endpoints": [{"url": "http://a/", "<<": {"url": "http://b/"}}]},
                }
            ]
        }
    },
}


def nested_merge_key(where):
    return ("--set-json", "config=" + json.dumps(NESTED_MERGE_KEYS[where]))


@requires_helm
@pytest.mark.parametrize("where", NESTED_MERGE_KEYS)
def test_the_schema_refuses_a_merge_key_at_any_depth_of_the_config(where):
    path = "/" + where.replace(".", "/").replace("[", "/").replace("]", "")
    error = schema_refusal(*nested_merge_key(where))
    assert f"'{path}/<<': false schema" in error, error


@requires_helm
@pytest.mark.parametrize("where", NESTED_MERGE_KEYS)
def test_a_merge_key_at_any_depth_of_the_config_fails_the_render_when_the_schema_is_skipped(where):
    error = helm_template_error("--skip-schema-validation", *nested_merge_key(where))
    assert f'{where}: the YAML merge key "<<" is refused' in error, error


def endpoints(*names):
    return (
        "--set-json",
        "config.proxy.endpoints=" + json.dumps([{"name": n, "port": 8080 + i} for i, n in enumerate(names)]),
    )


#: Values giving two Services one name, and the two the error names.
SERVICE_NAME_COLLISIONS = {
    "endpoint named like the dashboard Service": (
        endpoints("dashboard"),
        f"the dashboard Service and the Service of config.proxy.endpoints[0] (dashboard) are both named {FULLNAME}-dashboard",
    ),
    "two services names equal": (
        (*endpoints("a", "b"), "--set", "services.a.name=shared", "--set", "services.b.name=shared"),
        "the Service of config.proxy.endpoints[0] (a) and the Service of config.proxy.endpoints[1] (b) are both named shared",
    ),
    "a services name equal to the dashboard's": (
        ("--set", f"services.httpbin.name={FULLNAME}-dashboard"),
        f"the dashboard Service and the Service of config.proxy.endpoints[0] (httpbin) are both named {FULLNAME}-dashboard",
    ),
    "a services name equal to another endpoint's default": (
        (*endpoints("a", "b"), "--set", f"services.b.name={FULLNAME}-a"),
        f"the Service of config.proxy.endpoints[0] (a) and the Service of config.proxy.endpoints[1] (b) are both named {FULLNAME}-a",
    ),
    "endpoint named like the bundled PostgreSQL Service": (
        (*POSTGRESQL, *endpoints("database")),
        f"the bundled PostgreSQL Service and the Service of config.proxy.endpoints[0] (database) are both named {FULLNAME}-database",
    ),
}


@requires_helm
@SCHEMA_ON_AND_OFF
@pytest.mark.parametrize("case", SERVICE_NAME_COLLISIONS)
def test_two_services_of_one_name_fail_the_render_naming_both(case, schema):
    args, message = SERVICE_NAME_COLLISIONS[case]
    error = helm_template_error(*schema, *args)
    assert message in error, error


@requires_helm
def test_an_endpoint_named_like_the_dashboard_renders_once_its_service_is_renamed():
    manifests = helm_template(*endpoints("dashboard"), "--set", "services.dashboard.name=dashboard-endpoint")
    names = [m["metadata"]["name"] for m in of_kind(manifests, "Service")]
    assert names == [f"{FULLNAME}-dashboard", "dashboard-endpoint"]


@requires_helm
def test_the_dashboard_service_cannot_be_renamed_through_services():
    # Only an endpoint's Service is renamed: `services.dashboard` names an endpoint, and there is none of that name.
    error = helm_template_error("--set", "services.dashboard.name=other")
    assert "services.dashboard matches no endpoint of config.proxy.endpoints (httpbin)" in error, error


@requires_helm
def test_a_numeric_image_tag_is_refused():
    error = schema_refusal("--set", "image.tag=1950")
    assert "'/image/tag'" in error


@requires_helm
def test_an_image_tag_set_as_a_string_is_accepted():
    helm_template("--set-string", "image.tag=1950")


@requires_helm
def test_proxy_settings_from_the_settings_secret_merge_over_the_config(tmp_path, monkeypatch):
    secret = {"proxy": {"max_recorded_body_size": "1MiB"}}
    settings = configuration_from_the_pod(helm_template(*SETTINGS_SECRET), secret, tmp_path, monkeypatch)["proxy"]
    assert settings.max_recorded_body_size == 1024 * 1024
    assert [endpoint.name for endpoint in settings.endpoints] == ["httpbin"]


@requires_helm
def test_a_null_token_automount_still_mounts_no_token():
    # Helm drops a null value: the key is then absent, which the schema cannot refuse.
    manifests, _ = helm_install_dry_run("--set-json", "serviceAccount.automountServiceAccountToken=null")
    automounts = [m["automountServiceAccountToken"] for m in of_kind(manifests, "ServiceAccount")]
    assert automounts + [spec["automountServiceAccountToken"] for spec in pod_specs(manifests)] == [False] * 3


@requires_helm
@pytest.mark.parametrize("values", sorted((CHART / "ci").glob("*-values.yaml")), ids=lambda path: path.name)
def test_chart_testing_values_pass_the_schema(values):
    helm_template("--values", str(values))


HELM_DOCS = {
    "helm": (ROOT / "docs" / "start" / "helm.rst").read_text(),
    "upgrading": (ROOT / "docs" / "operate" / "upgrading.rst")
    .read_text()
    .split("\nHelm chart\n")[1]
    .split("\n.. _")[0],
}
# The examples the docs give as wrong.
DOCUMENTED_REFUSALS = ["--set 'networkPolicy.egress.dns.to=[]'", "--set image.tag=1950"]


def documented_set_options():
    """Every `--set`, `--set-json` and `--set-string` the Helm docs show, unwrapped from reStructuredText."""
    found = []
    for text in HELM_DOCS.values():
        flat = re.sub(r"\s+", " ", text.replace("``", " "))
        found += re.findall(r"--set(?:-json|-string)? (?:'[^']+'|\S+)", flat)
    return found


def documented_yaml_blocks():
    blocks = re.findall(r"\.\. code:: yaml\n\n((?:    .*\n|\n)+)", HELM_DOCS["helm"])
    return [yaml.safe_load(textwrap.dedent(block)) for block in blocks]


def test_docs_give_set_options_and_values_files():
    assert "--set postgresql.enabled=true" in documented_set_options()
    assert "--set resources.limits.memory=null" in documented_set_options()
    assert DOCUMENTED_REFUSALS[0] in documented_set_options()
    assert set(DOCUMENTED_TOGETHER) <= set(documented_set_options())
    assert len(documented_yaml_blocks()) == 5


#: Documented options given with others they need: a cap of 100MiB needs a budget of 200MiB at least.
DOCUMENTED_TOGETHER = {
    "--set config.proxy.max_request_body_size=100MiB": ["--set", "config.proxy.request_body_budget=256MiB"],
}


@requires_helm
@pytest.mark.parametrize("option", documented_set_options())
def test_every_documented_set_option_meets_the_schema(option):
    flag, value = option.split(" ", 1)
    if option in DOCUMENTED_REFUSALS:
        schema_refusal(flag, value.strip("'"))
    else:
        helm_template(flag, value.strip("'"), *DOCUMENTED_TOGETHER.get(option, []))


@requires_helm
@pytest.mark.parametrize("values", documented_yaml_blocks(), ids=lambda values: ",".join(values))
def test_every_documented_values_file_meets_the_schema(values, tmp_path):
    if set(values) == {"storage"}:
        pytest.skip("a HARP settings file, for the settings Secret, not chart values")
    path = tmp_path / "values.yaml"
    path.write_text(yaml.safe_dump(values))
    helm_template("--values", str(path))


def test_docs_say_the_schema_can_be_bypassed_and_pod_security_admission_is_then_the_only_check():
    text = " ".join((ROOT / "docs" / "start" / "helm.rst").read_text().split())
    assert "``--skip-schema-validation``" in text
    assert "Pod Security Admission" in text and "only check left" in text


def test_upgrade_notes_name_the_numeric_image_tag_break():
    for path in ("docs/operate/upgrading.rst", "changelog.d/1973.important.rst"):
        text = (ROOT / path).read_text()
        assert "--set-string image.tag=1950" in text or "``--set-string``" in text, path
        assert "``--set image.tag=1950``" in text, path
