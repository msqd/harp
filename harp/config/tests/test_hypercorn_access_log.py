"""The access log line links a request to its stored transaction: it carries the transaction id, the duration, and what
the client called its own request, as fields (#1799)."""

import logging
from types import SimpleNamespace

import pytest
from hypercorn.logging import Logger

from harp.config.adapters.hypercorn import HypercornAdapter


async def access_log(caplog, *, request_headers=(), response_headers=(), request_time=0.25, status=200):
    config = HypercornAdapter(system=SimpleNamespace(config={}))._create_hypercorn_config([])
    request = {
        "type": "http",
        "method": "GET",
        "path": "/slow",
        "query_string": b"token=secret",
        "http_version": "1.1",
        "scheme": "http",
        "client": ("127.0.0.1", 4242),
        "headers": [(name.encode(), value.encode("latin1")) for name, value in request_headers],
    }
    response = {"status": status, "headers": [(name.encode(), value.encode()) for name, value in response_headers]}
    with caplog.at_level(logging.INFO, logger="hypercorn.access"):
        await Logger(config).access(request, response, request_time)
    (record,) = [r for r in caplog.records if r.name == "hypercorn.access"]
    return record


async def test_the_line_carries_the_transaction_id_and_the_duration(caplog):
    record = await access_log(caplog, response_headers=[("x-request-id", "TX123")], request_time=10.07)

    assert record.transaction == "TX123"
    assert record.duration_ms == 10070
    assert (record.method, record.path, record.status) == ("GET", "/slow", 200)


async def test_the_query_string_stays_out_of_the_line(caplog):
    record = await access_log(caplog)

    assert record.path == "/slow"
    assert "secret" not in str(record.__dict__)


async def test_the_clients_request_id_is_its_own_field(caplog):
    record = await access_log(
        caplog,
        request_headers=[("x-request-id", "client-42")],
        response_headers=[("x-request-id", "TX123")],
    )

    assert (record.client_request_id, record.transaction) == ("client-42", "TX123")


async def test_without_a_client_request_id_the_field_is_absent(caplog):
    record = await access_log(caplog, response_headers=[("x-request-id", "TX123")])

    assert not hasattr(record, "client_request_id")


@pytest.mark.parametrize(
    "value",
    ["x" * 129, "bad\x01id", "new\x7fline", "caf\xe9", "", "a\tb"],
    ids=["too-long", "control", "del", "non-ascii", "empty", "tab"],
)
async def test_an_unfit_client_request_id_is_ignored(caplog, value):
    record = await access_log(caplog, request_headers=[("x-request-id", value)])

    assert not hasattr(record, "client_request_id")


async def test_a_client_request_id_of_128_printable_characters_is_kept(caplog):
    value = "a b~" * 32
    record = await access_log(caplog, request_headers=[("x-request-id", value)])

    assert record.client_request_id == value


async def test_a_response_without_transaction_has_no_transaction_field(caplog):
    record = await access_log(caplog, status=400)

    assert not hasattr(record, "transaction")


async def test_the_line_carries_the_client_address_without_its_port(caplog):
    record = await access_log(caplog)

    assert record.client == "127.0.0.1"


async def test_the_user_agent_is_logged(caplog):
    record = await access_log(caplog, request_headers=[("user-agent", "curl/8.5.0")])

    assert record.user_agent == "curl/8.5.0"


async def test_a_long_user_agent_is_truncated_and_control_characters_are_replaced(caplog):
    record = await access_log(caplog, request_headers=[("user-agent", "a\r\nb" + "x" * 300)])

    assert record.user_agent == "a??b" + "x" * 252
    assert len(record.user_agent) == 256


async def test_the_referer_never_reaches_the_line(caplog):
    record = await access_log(caplog, request_headers=[("referer", "http://a/?token=hunter2"), ("user-agent", "curl")])

    assert "hunter2" not in str(record.__dict__)
