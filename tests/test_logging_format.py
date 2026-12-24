import json
import re
import tomllib
from pathlib import Path
import logging
import subprocess
import sys

import pytest
import structlog

from harp._logging import InvalidLoggingFormat, build_logging_config, configure_logging, get_logger


@pytest.fixture
def restore_logging(monkeypatch):
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
    monkeypatch.delenv("LOGGING_FORMAT", raising=False)
    structlog.reset_defaults()
    configure_logging()


def test_default_format_is_pretty(monkeypatch):
    monkeypatch.delenv("LOGGING_FORMAT", raising=False)
    assert build_logging_config()["handlers"]["console"]["formatter"] == "pretty"


@pytest.mark.parametrize("name", ["json", "plain", "pretty", "keyvalue"])
def test_known_formats_are_accepted(monkeypatch, name):
    monkeypatch.setenv("LOGGING_FORMAT", name)
    assert build_logging_config()["handlers"]["console"]["formatter"] == name


def test_unknown_format_is_refused_naming_accepted_values(monkeypatch):
    monkeypatch.setenv("LOGGING_FORMAT", "nope")
    with pytest.raises(InvalidLoggingFormat) as exc_info:
        build_logging_config()
    message = str(exc_info.value)
    assert "nope" in message
    for name in ("json", "plain", "pretty", "keyvalue"):
        assert name in message
    assert "\n" not in message


def _log_from_elsewhere():
    """A record written by another logger after the one under test, as a late asyncio report would be."""
    logging.getLogger("elsewhere").error("unrelated")


def _line_of(err, logger):
    """The line of the only JSON record written by ``logger``, whatever else is on stderr."""
    (line,) = [line for line in err.splitlines() if line.startswith("{") and json.loads(line)["logger"] == logger]
    return line


def test_json_format_emits_one_object_per_line_with_fields(monkeypatch, capsys, restore_logging):
    monkeypatch.setenv("LOGGING_FORMAT", "json")
    structlog.reset_defaults()
    configure_logging()
    get_logger("harp.test").info("hello", user="bob")
    _log_from_elsewhere()
    line = _line_of(capsys.readouterr().err, "harp.test")
    record = json.loads(line)
    assert record["event"] == "hello"
    assert record["user"] == "bob"
    assert "\x1b[" not in line


def test_unknown_format_makes_command_line_fail_with_one_stderr_line():
    result = subprocess.run(
        [sys.executable, "-I", "-c", "from harp.commandline import entrypoint; entrypoint(['version'])"],
        env={"LOGGING_FORMAT": "nope", "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert "LOGGING_FORMAT" in lines[0]
    assert "json" in lines[0] and "pretty" in lines[0]


ROOT = Path(__file__).resolve().parents[1]


def test_docker_image_logs_json():
    assert re.search(r"^ENV .*\bLOGGING_FORMAT=json\b", (ROOT / "Dockerfile").read_text(), re.MULTILINE)


def test_kitchen_sink_sets_no_unread_log_level_variable():
    assert "HARP_LOG_LEVEL" not in (ROOT / "misc/kitchen-sink/compose.harp-docker.yml").read_text()


def test_ruff_enforces_lazy_logging_rules():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["ruff"]["lint"]
    assert "G" in config["extend-select"]


def test_empty_format_is_treated_as_unset(monkeypatch):
    monkeypatch.setenv("LOGGING_FORMAT", "")
    assert build_logging_config()["handlers"]["console"]["formatter"] == "pretty"


def _raise_and_log(logger):
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("failed")
    _log_from_elsewhere()


def test_json_format_keeps_native_tracebacks(monkeypatch, capsys, restore_logging):
    monkeypatch.setenv("LOGGING_FORMAT", "json")
    structlog.reset_defaults()
    configure_logging()
    _raise_and_log(get_logger("harp.test"))
    record = json.loads(_line_of(capsys.readouterr().err, "harp.test"))
    (exception,) = record["exception"]
    assert exception["exc_type"] == "ValueError"
    assert exception["exc_value"] == "boom"
    assert exception["frames"]


def test_json_format_keeps_stdlib_tracebacks(monkeypatch, capsys, restore_logging):
    monkeypatch.setenv("LOGGING_FORMAT", "json")
    structlog.reset_defaults()
    configure_logging()
    _raise_and_log(logging.getLogger("foreign.lib"))
    record = json.loads(_line_of(capsys.readouterr().err, "foreign.lib"))
    (exception,) = record["exception"]
    assert exception["exc_type"] == "ValueError"
    assert exception["exc_value"] == "boom"
    assert exception["frames"]


@pytest.mark.parametrize("logger_factory", [lambda: get_logger("harp.test"), lambda: logging.getLogger("foreign.lib")])
def test_keyvalue_format_keeps_tracebacks(monkeypatch, capsys, restore_logging, logger_factory):
    monkeypatch.setenv("LOGGING_FORMAT", "keyvalue")
    structlog.reset_defaults()
    configure_logging()
    _raise_and_log(logger_factory())
    err = capsys.readouterr().err
    assert "ValueError: boom" in err
    assert "Traceback" in err


def _raise_with_secret_local_and_log(logger):
    secret = "hunter2-SECRET"  # noqa: F841
    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("failed")
    _log_from_elsewhere()


@pytest.mark.parametrize(
    "logger, logger_factory",
    [("harp.test", lambda: get_logger("harp.test")), ("foreign.lib", lambda: logging.getLogger("foreign.lib"))],
)
def test_json_tracebacks_never_carry_frame_locals(monkeypatch, capsys, restore_logging, logger, logger_factory):
    monkeypatch.setenv("LOGGING_FORMAT", "json")
    structlog.reset_defaults()
    configure_logging()
    _raise_with_secret_local_and_log(logger_factory())
    err = capsys.readouterr().err
    (exception,) = json.loads(_line_of(err, logger))["exception"]
    assert exception["exc_type"] == "ValueError"
    assert exception["exc_value"] == "boom"
    assert exception["frames"]
    assert all("locals" not in frame for frame in exception["frames"])
    assert "hunter2-SECRET" not in err
