"""
`Expect` stops at HARP, which answers it and reads the whole body before it forwards: through a real server, to an
upstream that never sends `100 Continue`, on every upstream transport.
"""

import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest
from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import ResponseReceived
from hypercorn.asyncio import serve
from hypercorn.config import Config

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_client.events import EVENT_FILTER_HTTP_CLIENT_REQUEST
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.events import EVENT_FILTER_PROXY_REQUEST, EVENT_TRANSACTION_MESSAGE
from harp_apps.proxy.settings.remote import Remote

MAX_CONNECTIONS = 2
TIMEOUT = 2.0  # of HARP towards the upstream: a request held shows as a 504 (or no answer at all) quickly


class Dispatcher:
    """Keeps the recorded requests, and sets `Expect` at the event asked for, as a rule would."""

    def __init__(self, expect_set_at=None):
        self.expect_set_at = expect_set_at
        self.received = []

    async def adispatch(self, event_id, event=None):
        if event_id == self.expect_set_at:
            event.request.headers["Expect"] = "100-continue"
        if event_id == EVENT_TRANSACTION_MESSAGE and event.message.kind == "request":
            self.received.append(event.message.received_headers)
        return event


@pytest.fixture(params=TRANSPORT_TYPES)
def transport_type(request):
    return request.param


@asynccontextmanager
async def proxy(url, transport_type, dispatcher=None, remote=None, timeout=TIMEOUT):
    """The port of a HARP proxying to the url, or to the remote given."""
    dispatcher = dispatcher or Dispatcher()
    transport = transport_class(transport_type)(limits=httpx.Limits(max_connections=MAX_CONNECTIONS))
    client = httpx.AsyncClient(transport=AsyncFilterableTransport(transport, dispatcher), timeout=timeout)
    remote = remote or Remote.from_settings_dict({"endpoints": [{"url": url}]})
    controller = HttpProxyController(remote, http_client=client, name="api", dispatcher=dispatcher)
    kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    shutdown, port, config = asyncio.Event(), get_available_network_port(), Config()
    config.bind = [f"127.0.0.1:{port}"]
    config.graceful_timeout = 1
    server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
    try:
        yield port
    finally:
        # First: it ends a request held towards the upstream, which the server would wait for. Neither may hold the tests.
        closing = asyncio.ensure_future(client.aclose())
        await asyncio.wait([closing], timeout=2 * TIMEOUT)
        shutdown.set()
        await asyncio.wait([server], timeout=2 * TIMEOUT)
        assert closing.done() and server.done()


def message(*headers: bytes, body=b"hi") -> bytes:
    lines = [b"POST / HTTP/1.1", b"Host: x", b"Content-Length: %d" % len(body), *headers]
    return b"\r\n".join(lines) + b"\r\n\r\n" + body


async def exchange(port, raw: bytes) -> bytes:
    """What HARP answers, until it closes the connection."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw)
    try:
        return await asyncio.wait_for(reader.read(), timeout=2 * TIMEOUT)
    finally:
        writer.close()


def forwarded(server) -> tuple[bytes, bytes]:
    """The head and the body of the only request the upstream got."""
    (request,) = server.requests
    head, _, body = request.partition(b"\r\n\r\n")
    return head.lower(), body


@pytest.mark.parametrize(
    "headers",
    [
        (b"Expect: 100-continue",),
        (b"eXPECT: 100-Continue",),
        (b"Expect: 100-continue", b"Expect: 100-continue"),
        (b"Expect: something-else",),
        (b"Expect: 100-continue, something-else",),
        (b"Expect: 100-continue", b"Connection: close, Expect"),
    ],
    ids=["usual", "other-case", "several-lines", "other-value", "list", "named-by-connection"],
)
@pytest.mark.parametrize("body", [b"hi", b""], ids=["body", "no-body"])
async def test_expect_is_not_forwarded(transport_type, headers, body):
    async with RawServer() as server, proxy(server.url, transport_type) as port:
        answer = await exchange(port, message(b"Connection: close", *headers, body=body))

    assert b"HTTP/1.1 200" in answer
    head, received = forwarded(server)
    assert b"expect" not in head
    assert received == body


@pytest.mark.parametrize("event", [EVENT_FILTER_PROXY_REQUEST, EVENT_FILTER_HTTP_CLIENT_REQUEST])
async def test_expect_set_by_a_rule_is_not_forwarded(transport_type, event):
    async with RawServer() as server, proxy(server.url, transport_type, Dispatcher(expect_set_at=event)) as port:
        answer = await exchange(port, message(b"Connection: close"))

    assert answer.startswith(b"HTTP/1.1 200")
    assert b"expect" not in forwarded(server)[0]


async def test_a_client_waiting_for_100_continue_gets_it_from_harp(transport_type):
    async with RawServer() as server, proxy(server.url, transport_type) as port:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        head, _, body = message(b"Connection: close", b"Expect: 100-continue").rpartition(b"\r\n\r\n")
        writer.write(head + b"\r\n\r\n")
        interim = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=TIMEOUT)
        assert server.requests == []
        writer.write(body)
        final = await asyncio.wait_for(reader.read(), timeout=2 * TIMEOUT)
        writer.close()

    assert interim.startswith(b"HTTP/1.1 100")
    assert final.startswith(b"HTTP/1.1 200")
    assert forwarded(server)[1] == b"hi"


async def test_expect_is_not_forwarded_from_http2(transport_type):
    h2 = H2Connection(H2Configuration(client_side=True))
    h2.initiate_connection()
    request = [
        (":method", "POST"),
        (":path", "/"),
        (":scheme", "http"),
        (":authority", "x"),
        ("expect", "100-continue"),
    ]
    h2.send_headers(1, request)
    h2.send_data(1, b"hi", end_stream=True)

    async with RawServer() as server, proxy(server.url, transport_type) as port:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(h2.data_to_send())
        response = None
        while response is None:
            events = h2.receive_data(await asyncio.wait_for(reader.read(65535), timeout=2 * TIMEOUT))
            response = next((dict(event.headers) for event in events if isinstance(event, ResponseReceived)), None)
        writer.close()

    assert response[b":status"] == b"200"
    head, body = forwarded(server)
    assert b"expect" not in head
    assert body == b"hi"


async def test_the_recorded_request_keeps_expect(transport_type):
    dispatcher = Dispatcher()
    async with RawServer() as server, proxy(server.url, transport_type, dispatcher) as port:
        await exchange(port, message(b"Connection: close", b"Expect: 100-continue"))

    assert [headers.getall("expect") for headers in dispatcher.received] == [["100-continue"]]


async def test_the_pool_is_free_after_clients_sending_expect_left(transport_type):
    async def leave():
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(message(b"Expect: 100-continue"))
        await writer.drain()
        await asyncio.sleep(0.2)
        writer.close()

    async with RawServer() as server, proxy(server.url, transport_type) as port:
        await asyncio.gather(*(leave() for _ in range(5 * MAX_CONNECTIONS)))
        answer = await exchange(port, message(b"Connection: close"))

    assert answer.startswith(b"HTTP/1.1 200")
