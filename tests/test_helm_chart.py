"""The Helm chart starts the image this repository builds."""

import base64
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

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
    manifests = [manifest for manifest in yaml.safe_load_all(result.stdout.split("MANIFEST:\n")[1]) if manifest]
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
