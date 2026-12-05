import importlib

import pytest
from prometheus_client import REGISTRY
from prometheus_client.exposition import generate_latest

PROMETHEUS_CLIENT_DEFAULTS = ("python_", "process_", "platform_")

#: Every module that defines a metric.
METRIC_MODULES = (
    "harp.commandline.server",
    "harp.utils.background",
    "harp_apps.janitor.worker",
    "harp_apps.metrics.constants",
    "harp_apps.rules.metrics",
    "harp_apps.storage.worker",
)

OLD_NAMES = (
    "async_worker_queue_backlog",
    "controller_exceptions_count",
    "controller_requests_count",
    "controller_requests_in_progress",
    "controller_requests_time",
    "controller_responses_count",
    "dropped",
    "harp",
    "remote_exceptions_count",
    "remote_requests_count",
    "remote_requests_in_progress",
    "remote_requests_time",
    "remote_responses_count",
    "rules_failures_count",
    "storage_blobs",
    "storage_blobs_orphans",
    "storage_messages",
    "storage_transactions",
)

NEW_NAMES = (
    "harp_async_worker_queue_backlog",
    "harp_controller_exceptions",
    "harp_controller_requests",
    "harp_controller_requests_in_progress",
    "harp_controller_requests_time",
    "harp_controller_responses",
    "harp_dropped",
    "harp_remote_exceptions",
    "harp_remote_requests",
    "harp_remote_requests_in_progress",
    "harp_remote_requests_time",
    "harp_remote_responses",
    "harp_rules_failures",
    "harp_state",
    "harp_storage_blobs",
    "harp_storage_blobs_orphans",
    "harp_storage_messages",
    "harp_storage_transactions",
)


def _load() -> str:
    for module in METRIC_MODULES:
        importlib.import_module(module)
    return generate_latest(REGISTRY).decode()


def _exposed_names() -> set[str]:
    return {line.split("{")[0].split(" ")[0] for line in _load().splitlines() if line and not line.startswith("#")}


def _declared_families() -> set[str]:
    return {line.split()[2].removesuffix("_total") for line in _load().splitlines() if line.startswith("# TYPE ")}


def test_every_exposed_metric_starts_with_harp():
    unprefixed = {
        name
        for name in _exposed_names()
        if not name.startswith("harp_") and not name.startswith(PROMETHEUS_CLIENT_DEFAULTS)
    }

    assert unprefixed == set()


def test_no_old_metric_name_remains():
    names = _exposed_names() | _declared_families()

    assert not names.intersection(OLD_NAMES)
    assert not {name for name in names if name.endswith("_count_total")}


@pytest.mark.parametrize("name", NEW_NAMES)
def test_renamed_metric_is_exposed(name):
    assert name in _declared_families()
