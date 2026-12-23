import logging

import pytest
import structlog
from structlog.testing import capture_logs
from whistle import Event

from harp._logging import get_logger
from harp.event_dispatcher import LoggingAsyncEventDispatcher


async def test_dispatch_is_logged_at_debug_only(caplog):
    dispatcher = LoggingAsyncEventDispatcher(logger=get_logger("test.dispatcher"))

    with caplog.at_level(logging.INFO, logger="test.dispatcher"):
        await dispatcher.adispatch("foo", Event())

    assert caplog.records == []


async def test_dispatch_is_still_logged_at_debug(caplog):
    dispatcher = LoggingAsyncEventDispatcher(logger=get_logger("test.dispatcher"))

    with caplog.at_level(logging.DEBUG, logger="test.dispatcher"):
        await dispatcher.adispatch("foo", Event())

    assert [r.levelno for r in caplog.records] == [logging.DEBUG]
    assert "[Dispatch]" in caplog.records[0].getMessage()


async def test_dispatch_log_carries_fields():
    dispatcher = LoggingAsyncEventDispatcher(logger=structlog.get_logger("test.dispatcher"))

    with capture_logs() as logs:
        await dispatcher.adispatch("foo", Event())

    assert logs == [{"event": "⚡️ [Dispatch]", "log_level": "debug", "event_id": "foo", "event_type": "Event"}]


def test_add_listener_log_carries_fields():
    dispatcher = LoggingAsyncEventDispatcher(logger=structlog.get_logger("test.dispatcher"))

    async def listener(event):
        pass

    with capture_logs() as logs:
        dispatcher.add_listener("foo", listener)

    assert logs == [{"event": "👂 [Add]", "log_level": "debug", "event_id": "foo", "listener": listener}]


async def test_dispatch_failure_log_carries_fields():
    dispatcher = LoggingAsyncEventDispatcher(logger=structlog.get_logger("test.dispatcher"))

    async def listener(event):
        raise ValueError("boom")

    dispatcher.add_listener("foo", listener)

    with capture_logs() as logs, pytest.raises(ValueError):
        await dispatcher.adispatch("foo", Event())

    (error,) = [log for log in logs if log["log_level"] == "error"]
    assert error["event"] == "⚡️ [Error]"
    assert error["event_id"] == "foo"
    assert error["event_type"] == "Event"
    assert error["error_type"] == "ValueError"
    assert error["error"] == "boom"
