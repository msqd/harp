"""The shipped Prometheus alert rules only reference metrics that exist (#1801)."""

import re
from pathlib import Path

import pytest
import yaml

from harp import ROOT_DIR
from harp_apps.metrics.tests.test_metric_names import _declared_families

RULES = Path(ROOT_DIR) / "misc" / "prometheus" / "alerts.yml"
METRIC = re.compile(r"\bharp_[a-z0-9_]+")


def _rules() -> list[dict]:
    return [rule for group in yaml.safe_load(RULES.read_text())["groups"] for rule in group["rules"]]


def test_rules_have_the_alert_shape():
    rules = _rules()

    assert rules
    for rule in rules:
        assert {"alert", "expr", "labels", "annotations"} <= rule.keys()
        assert rule["labels"]["severity"] in {"warning", "critical"}
        assert {"summary", "description"} <= rule["annotations"].keys()


def test_alert_names_are_unique():
    names = [rule["alert"] for rule in _rules()]

    assert len(names) == len(set(names))


@pytest.mark.parametrize(
    "name",
    [
        "harp_state",
        "harp_proxy_pool_size",
        "harp_dropped_total",
        "harp_async_worker_queue_backlog",
        "harp_controller_responses_total",
    ],
)
def test_rules_cover_the_states_that_page(name):
    assert name in " ".join(rule["expr"] for rule in _rules())


def test_endpoint_alerts_do_not_read_the_up_gauge():
    # an idle endpoint reads up=0 while CHECKING
    assert "harp_proxy_endpoint_up" not in " ".join(rule["expr"] for rule in _rules())


@pytest.mark.parametrize("rule", _rules(), ids=lambda rule: rule["alert"])
def test_every_metric_of_a_rule_exists(rule):
    families = _declared_families()
    # counters are exposed with _total and _created suffixes, which the family name drops
    exposed = families | {f"{name}_total" for name in families} | {f"{name}_created" for name in families}

    referenced = set(METRIC.findall(rule["expr"].replace('harp_state="', '"')))

    assert referenced
    assert referenced <= exposed
