"""Keep every kitchen-sink run mode's example configuration loadable."""

from pathlib import Path

import pytest
import yaml

CONFIG_DIR = Path(__file__).resolve().parents[1] / "misc" / "kitchen-sink" / "etc"


@pytest.mark.parametrize("path", sorted(CONFIG_DIR.glob("*.yml")), ids=lambda path: path.name)
def test_kitchen_sink_configuration_is_valid_yaml(path):
    assert isinstance(yaml.safe_load(path.read_text()), dict)


KITCHEN_SINK = CONFIG_DIR.parent


def _compose(name="compose.yml"):
    return yaml.safe_load((KITCHEN_SINK / name).read_text())


def test_kitchen_sink_images_are_pinned_by_digest():
    for name, service in _compose()["services"].items():
        if name.startswith("api"):
            continue  # httpbin backends, not part of the observability stack
        assert "@sha256:" in service["image"], name


def test_prometheus_loads_the_shipped_alert_rules_not_a_copy():
    volumes = _compose()["services"]["prometheus"]["volumes"]

    assert "../prometheus/alerts.yml:/etc/prometheus/harp-alerts.yml:ro" in volumes
    assert not (KITCHEN_SINK / "prometheus" / "alerts.yml").exists()


@pytest.mark.parametrize(
    "config, targets",
    [("proxy.yml", "targets.yml"), ("proxy.docker.yml", "targets.docker.yml")],
)
def test_prometheus_scrapes_the_metrics_port_of_each_mode(config, targets):
    port = yaml.safe_load((CONFIG_DIR / config).read_text())["dashboard"]["metrics_port"]
    scraped = yaml.safe_load((KITCHEN_SINK / "prometheus" / targets).read_text())

    assert [target.rsplit(":", 1)[1] for entry in scraped for target in entry["targets"]] == [str(port)]


def test_docker_mode_scrapes_the_container_and_enables_metrics():
    override = _compose("compose.harp-docker.yml")["services"]

    assert "./prometheus/targets.docker.yml:/etc/prometheus/targets.yml:ro" in override["prometheus"]["volumes"]
    assert "--enable metrics" in override["harp-proxy"]["command"]


def test_grafana_has_no_login_form_and_no_admin_password():
    environment = " ".join(_compose()["services"]["grafana"]["environment"])

    assert "GF_AUTH_DISABLE_LOGIN_FORM=true" in environment
    assert "PASSWORD" not in environment
