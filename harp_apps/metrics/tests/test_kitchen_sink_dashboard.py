"""The kitchen-sink Grafana dashboard only reads metrics that exist (#796)."""

import json
import re
from pathlib import Path

import pytest
import yaml

from harp import ROOT_DIR
from harp_apps.metrics.tests.test_metric_names import _load

KITCHEN_SINK = Path(ROOT_DIR) / "misc" / "kitchen-sink"
DASHBOARD = KITCHEN_SINK / "grafana" / "dashboards" / "harp.json"
DATASOURCES = KITCHEN_SINK / "grafana" / "provisioning" / "datasources" / "prometheus.yml"
METRIC = re.compile(r"\bharp_[a-z0-9_]+")
SUFFIXES = {
    "counter": ("_total", "_created"),
    "gauge": ("",),
    "histogram": ("_bucket", "_count", "_sum", "_created"),
    "info": ("_info",),
}


def _exposed() -> set[str]:
    names = set()
    for line in _load().splitlines():
        if line.startswith("# TYPE "):
            _, _, name, kind = line.split()
            names |= {name.removesuffix("_total") + suffix for suffix in SUFFIXES.get(kind, ("",))}
    return names


def _dashboard() -> dict:
    return json.loads(DASHBOARD.read_text())


def _queries() -> list[str]:
    return [target["expr"] for panel in _dashboard()["panels"] for target in panel.get("targets", [])]


def test_dashboard_has_panels_with_queries():
    assert len(_dashboard()["panels"]) >= 6
    assert all(panel["targets"] for panel in _dashboard()["panels"])


@pytest.mark.parametrize("expr", _queries())
def test_every_metric_of_a_query_exists(expr):
    referenced = set(METRIC.findall(expr))

    assert referenced
    assert referenced <= _exposed()


@pytest.mark.parametrize(
    "needle",
    [
        "harp_controller_requests_total",
        "harp_controller_requests_time_bucket",
        "harp_controller_responses_total",
        "harp_remote_requests_total",
        "harp_proxy_pool_size",
        "0.5",
        "0.95",
        "0.99",
    ],
)
def test_dashboard_covers_what_the_issue_asks(needle):
    assert needle in " ".join(_queries())


def test_dashboard_reads_the_provisioned_datasource():
    uids = {panel["datasource"]["uid"] for panel in _dashboard()["panels"]}
    datasources = yaml.safe_load(DATASOURCES.read_text())["datasources"]

    assert uids == {source["uid"] for source in datasources}
