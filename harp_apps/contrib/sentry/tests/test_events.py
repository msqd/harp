import sys

import sentry_sdk

from harp_apps.contrib.sentry.__app__ import init_sentry

PASSWORD = "s3cr3t-passw0rd"


def test_events_carry_no_command_line_secret(sink, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["harp", "start", "--set", f"storage.url=postgresql://u:{PASSWORD}@db/harp"])
    init_sentry("https://key@sentry.invalid/1")

    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        sentry_sdk.capture_exception(exc)
    sentry_sdk.flush()

    assert len(sink.events) == 1
    assert PASSWORD not in repr(sink.events)


def test_events_carry_no_secret_held_in_a_local_variable(sink):
    init_sentry("https://key@sentry.invalid/1")

    def connect():
        url = f"postgresql://u:{PASSWORD}@db/harp"  # noqa: F841
        raise RuntimeError("connection failed")

    try:
        connect()
    except RuntimeError as exc:
        sentry_sdk.capture_exception(exc)
    sentry_sdk.flush()

    assert len(sink.events) == 1
    assert PASSWORD not in repr(sink.events)
