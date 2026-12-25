"""
What the proxy does with a real upstream, on every upstream transport (the default aiohttp one and httpx's fallback).

respx mocks httpx's transport only, so the tests here talk to a raw server on a socket: the transport is the real one.
"""

import asyncio
import logging
import time

import httpx
import pytest
from hishel import SpecificationPolicy

from harp.http import HttpRequest, HttpResponse, UpstreamDisconnected
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.proxy.constants import CHECKING, DOWN, UP
from harp.utils.tpdex import tpdex
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.events import EVENT_FILTER_PROXY_REQUEST, EVENT_TRANSACTION_ENDED, EVENT_TRANSACTION_MESSAGE
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

CUT_SHORT = b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\npartial"
CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nfirst\r\n6\r\nsecond\r\n0\r\n\r\n"
CACHEABLE = b"HTTP/1.1 200 OK\r\nCache-Control: max-age=300\r\nContent-Length: 5\r\n\r\nfresh"


@pytest.fixture(params=TRANSPORT_TYPES)
async def transport(request):
    transport = transport_class(request.param)()
    yield transport
    await transport.aclose()


def controller_for(
    url, transport, *, timeout=5.0, client=None, dispatcher=None, **remote_settings
) -> HttpProxyController:
    remote = Remote.from_settings_dict(
        {
            "liveness": {"type": "naive"},
            "endpoints": [{"url": url}],
            "break_on": ["http_5xx", "network_error"],
            **remote_settings,
        }
    )
    client = client or httpx.AsyncClient(transport=transport, timeout=timeout)
    return HttpProxyController(remote, http_client=client, dispatcher=dispatcher, name="api")


class EndedTransactions:
    """Keeps the transactions a controller ends."""

    def __init__(self):
        self.ended = []

    async def adispatch(self, event_id, event=None):
        if event_id == EVENT_TRANSACTION_ENDED:
            self.ended.append(event.transaction)
        return event


async def read_all(response: HttpResponse) -> bytes:
    return b"".join([chunk async for chunk in response.stream])


async def test_body_streams_through_intact(transport):
    async with RawServer(CHUNKED) as server:
        controller = controller_for(server.url, transport)

        response = await controller(HttpRequest())

        assert response.status == 200
        assert await read_all(response) == b"firstsecond"


async def test_live_success_counts_once_the_body_is_read(transport):
    async with RawServer() as server:
        controller = controller_for(server.url, transport)
        endpoint = controller.remote[server.url]

        response = await controller(HttpRequest())
        assert endpoint.status == CHECKING

        assert await read_all(response) == b"ok"
        assert endpoint.status == UP


async def test_body_cut_short_is_an_upstream_disconnection_and_one_failure(transport, caplog):
    async with RawServer(CUT_SHORT, close=True) as server:
        controller = controller_for(server.url, transport, liveness={"type": "naive", "failure_threshold": 1})
        endpoint = controller.remote[server.url]
        endpoint.status = UP

        response = await controller(HttpRequest())
        with caplog.at_level(logging.DEBUG), pytest.raises(UpstreamDisconnected):
            await read_all(response)

    assert endpoint.status == DOWN
    warnings = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].exc_info is None


@pytest.mark.parametrize(
    ["server", "status", "timeout"],
    [
        [{"delay": 1}, 504, 0.2],
        # The upstream answers at once: a generous timeout, or a stalled event loop (the server shares it) lets the
        # timeout fire before the answer is processed, and a reset is then rightly reported as a timeout.
        [{"reset": True}, 503, 5.0],
        [{"replies": (b"",)}, 502, 5.0],
    ],
    ids=["read-timeout", "reset", "closed-without-answer"],
)
async def test_network_errors_are_answered_and_break_the_endpoint(transport, server, status, timeout):
    options = dict(server)
    async with RawServer(*options.pop("replies", ()), **options) as running:
        controller = controller_for(
            running.url, transport, timeout=timeout, liveness={"type": "naive", "failure_threshold": 1}
        )
        endpoint = controller.remote[running.url]
        endpoint.status = UP
        asyncio.get_running_loop().call_later(0.002, time.sleep, 0.4)  # a stalled loop, as a loaded CI runner has

        response = await controller(HttpRequest())
        await read_all(response)

    assert response.status == status
    assert endpoint.status == DOWN


async def test_connection_refused_is_answered_and_breaks_the_endpoint(transport):
    controller = controller_for("http://127.0.0.1:1", transport, liveness={"type": "naive", "failure_threshold": 1})
    endpoint = controller.remote["http://127.0.0.1:1"]
    endpoint.status = UP

    response = await controller(HttpRequest())
    await read_all(response)

    assert (response.status, endpoint.status) == (503, DOWN)


async def test_5xx_breaks_the_endpoint_before_the_body_is_read(transport):
    async with RawServer(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 4\r\n\r\ndown") as server:
        controller = controller_for(server.url, transport, liveness={"type": "naive", "failure_threshold": 1})
        endpoint = controller.remote[server.url]
        endpoint.status = UP

        response = await controller(HttpRequest())

        assert endpoint.status == DOWN
        assert await read_all(response) == b"down"


def cached(transport, blobs=None) -> httpx.AsyncClient:
    cache = AsyncCacheTransport(
        next_transport=transport,
        storage=AsyncStorage(blobs or MemoryBlobStorage()),
        policy=SpecificationPolicy(),
    )

    async def endpoint(request: httpx.Request) -> None:
        request.extensions.setdefault("harp", {"endpoint": "test-endpoint"})

    return httpx.AsyncClient(transport=cache, event_hooks={"request": [endpoint]})


async def test_a_cacheable_response_is_served_from_the_cache_without_reaching_the_upstream_again(transport):
    async with RawServer(CACHEABLE) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        bodies = [await read_all(await controller(HttpRequest())) for _ in range(2)]

        assert bodies == [b"fresh", b"fresh"]
        assert len(server.requests) == 1


async def test_concurrent_misses_are_one_upstream_fetch(transport):
    async with RawServer(CACHEABLE, delay=0.1) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        async def fetch():
            return await read_all(await controller(HttpRequest()))

        bodies = await asyncio.gather(*(fetch() for _ in range(5)))

        assert bodies == [b"fresh"] * 5
        assert len(server.requests) == 1


# A head and a first chunk, then (after the server's pause) the rest of the body.
SSE_SLOWLY = (
    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: 13\r\n\r\ndata: one\n\n",
    b"x\n",
)
SSE_WITHOUT_LENGTH_SLOWLY = (
    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\nb\r\ndata: one\n\n\r\n",
    b"2\r\nx\n\r\n0\r\n\r\n",
)
NDJSON_SLOWLY = (
    b"HTTP/1.1 200 OK\r\nContent-Type: Application/X-NDJSON; charset=utf-8\r\nTransfer-Encoding: chunked\r\n\r\n"
    b"3\r\n{}\n\r\n",
    b"3\r\n{}\n\r\n0\r\n\r\n",
)
JSON_WITHOUT_LENGTH_SLOWLY = (
    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n1\r\n[\r\n",
    b"1\r\n]\r\n0\r\n\r\n",
)
LENGTH_KNOWN_SLOWLY = (
    b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\nfirst",
    b"second",
)


PAUSE = 0.5  # seconds the consumer sits on the first chunk: ttfb and elapsed are this far apart whatever the load


async def serve_and_end(transport, *replies):
    """
    Serves the reply in pieces and reads it slowly. The pause sits between the first chunk read and the release of the
    rest, so elapsed exceeds ttfb by at least PAUSE by construction, not by the speed of a loop that may stall.
    """
    dispatcher = EndedTransactions()
    gate = asyncio.Event()
    async with RawServer(*replies, gate=gate) as server:
        controller = controller_for(server.url, transport, dispatcher=dispatcher)
        chunks = aiter((await controller(HttpRequest())).stream)
        await anext(chunks)
        await asyncio.sleep(PAUSE)
        gate.set()
        [_ async for _ in chunks]
    (transaction,) = dispatcher.ended
    assert transaction.elapsed - transaction.ttfb >= PAUSE * 1000
    assert tpdex(transaction.ttfb) != tpdex(transaction.elapsed)  # the two gradings can be told apart
    return transaction


async def test_event_stream_is_graded_on_time_to_first_byte_even_with_a_length(transport):
    transaction = await serve_and_end(transport, SSE_SLOWLY)

    assert transaction.tpdex == tpdex(transaction.ttfb)


@pytest.mark.parametrize("reply", [SSE_WITHOUT_LENGTH_SLOWLY, NDJSON_SLOWLY], ids=["event-stream", "ndjson"])
async def test_streaming_content_type_without_a_length_is_graded_on_time_to_first_byte(transport, reply):
    transaction = await serve_and_end(transport, reply)

    assert transaction.tpdex == tpdex(transaction.ttfb)


async def test_chunked_json_without_a_length_is_graded_on_time_to_last_byte(transport):
    transaction = await serve_and_end(transport, JSON_WITHOUT_LENGTH_SLOWLY)

    assert transaction.tpdex == tpdex(transaction.elapsed)


async def test_response_with_a_length_is_graded_on_time_to_last_byte(transport):
    transaction = await serve_and_end(transport, LENGTH_KNOWN_SLOWLY)

    assert transaction.tpdex == tpdex(transaction.elapsed)


async def test_a_proxied_response_carries_the_transaction_id_as_request_id(transport):
    async with RawServer() as server:
        ended = EndedTransactions()
        controller = controller_for(server.url, transport, dispatcher=ended)

        response = await controller(HttpRequest())
        await read_all(response)

        assert response.headers["x-request-id"] == ended.ended[0].id


async def test_a_response_from_the_cache_carries_its_own_transaction_id(transport):
    async with RawServer(CACHEABLE) as server:
        ended = EndedTransactions()
        controller = controller_for(server.url, transport, client=cached(transport), dispatcher=ended)

        responses = [await controller(HttpRequest()) for _ in range(2)]
        for response in responses:
            await read_all(response)

        assert [r.headers["x-request-id"] for r in responses] == [t.id for t in ended.ended]
        assert len({t.id for t in ended.ended}) == 2


async def test_an_error_response_carries_the_transaction_id_as_request_id(transport):
    ended = EndedTransactions()
    controller = controller_for("http://127.0.0.1:1", transport, dispatcher=ended)

    response = await controller(HttpRequest())

    assert (response.status, response.headers["x-request-id"]) == (503, ended.ended[0].id)


async def test_the_request_id_of_the_client_is_not_the_transaction_id_nor_the_response_one(transport):
    async with RawServer() as server:
        ended = EndedTransactions()
        controller = controller_for(server.url, transport, dispatcher=ended)

        response = await controller(HttpRequest(headers={"x-request-id": "client-chosen"}))
        await read_all(response)

        assert response.headers.getall("x-request-id") == [ended.ended[0].id]
        assert ended.ended[0].id != "client-chosen"


async def test_the_upstream_request_id_does_not_leak_to_the_client(transport):
    async with RawServer(b"HTTP/1.1 200 OK\r\nX-Request-Id: upstream-one\r\nContent-Length: 2\r\n\r\nok") as server:
        ended = EndedTransactions()
        controller = controller_for(server.url, transport, dispatcher=ended)

        response = await controller(HttpRequest())
        await read_all(response)

        assert response.headers.getall("x-request-id") == [ended.ended[0].id]


class RecordedResponses:
    """Keeps the responses a controller records."""

    def __init__(self):
        self.recorded = []

    async def adispatch(self, event_id, event=None):
        if event_id == EVENT_TRANSACTION_MESSAGE and isinstance(event.message, HttpResponse):
            self.recorded.append(event.message)
        return event


async def test_the_recorded_response_does_not_hold_the_request_id(transport):
    async with RawServer() as server:
        recorded = RecordedResponses()
        controller = controller_for(server.url, transport, dispatcher=recorded)

        response = await controller(HttpRequest())
        await read_all(response)

        assert "x-request-id" in response.headers
        assert "x-request-id" not in recorded.recorded[0].headers


class AnsweringRule:
    """A filter answering the request itself, as a rule does."""

    def __init__(self):
        self.ended = EndedTransactions()

    async def adispatch(self, event_id, event=None):
        if event_id == EVENT_FILTER_PROXY_REQUEST:
            event.set_response(HttpResponse("answered by a rule", status=418))
        return await self.ended.adispatch(event_id, event)


async def test_a_response_answered_by_a_rule_carries_the_transaction_id(transport):
    rule = AnsweringRule()
    controller = controller_for("http://127.0.0.1:1", transport, dispatcher=rule)

    response = await controller(HttpRequest())
    await read_all(response)

    assert (response.status, response.headers["x-request-id"]) == (418, rule.ended.ended[0].id)
