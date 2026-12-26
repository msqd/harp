"""
What the generator emits for the dashboard: the types of the API responses next to the settings, without adding the
former to the settings reference. The TypeScript itself is committed, and CI checks it is up to date.
"""

import json
import runpy
from pathlib import Path

import pytest

from tools.typescript import collect_models, generate_schema

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def passthrough_tools(tmp_path, monkeypatch):
    """Stands for json2ts and prettier, which need node: what they are given is written out unchanged."""
    for name, script in (("JSON2TS", 'cat "$1"'), ("PRETTIER", "cat")):
        tool = tmp_path / name
        tool.write_text(f"#!/bin/sh\n{script}\n")
        tool.chmod(0o755)
        monkeypatch.setattr(f"tools.typescript.{name}", str(tool))


def test_responses_are_typed_but_left_out_of_the_settings_reference(tmp_path, passthrough_tools):
    generator = runpy.run_path(str(REPO_ROOT / "bin" / "generate_ts_types"), run_name="generator")
    types, reference = tmp_path / "types.d.ts", tmp_path / "schema.json"

    generator["generate_typescript_definitions_for_application"](
        "dashboard", destination=types, schema_destination=reference, namespace="Apps.Dashboard"
    )

    referenced = set(json.loads(reference.read_text())["$defs"])
    assert "DashboardSettings" in referenced
    for name in ("ApiError", "Overview", "SystemSettings", "Transaction", "TransactionMessage", "ProxyRemote"):
        assert f'"{name}":' in types.read_text()
        assert name not in referenced


@pytest.fixture(scope="module")
def definitions():
    return generate_schema(collect_models("dashboard"))["$defs"]


@pytest.mark.parametrize("field", ["count", "errors", "meanDuration", "meanTpdex"])
def test_what_a_gap_bucket_leaves_empty_is_nullable(definitions, field):
    bucket = definitions["OverviewBucket"]

    assert field in bucket["required"]
    assert {"type": "null"} in bucket["properties"][field]["anyOf"]


def test_a_key_that_can_be_absent_is_optional_and_not_nullable(definitions):
    bucket = definitions["OverviewBucket"]

    assert "dropped" not in bucket["required"]
    assert bucket["properties"]["dropped"]["type"] == "object"


def test_a_decimal_is_typed_as_the_string_the_api_sends(definitions):
    assert definitions["SummaryRate"]["properties"]["rate"]["type"] == "string"


def test_system_settings_are_an_open_object(definitions):
    assert definitions["SystemSettings"]["type"] == "object"
    assert definitions["SystemSettings"]["additionalProperties"] is True


def test_no_type_is_named_after_a_field_or_a_parametrization(definitions):
    assert "RootModelDictStrAny" not in definitions
    bucket = definitions["OverviewBucket"]["properties"]

    assert "title" not in bucket["dropped"]
    assert "title" not in definitions["SystemStorage"]["properties"]["settings"]
