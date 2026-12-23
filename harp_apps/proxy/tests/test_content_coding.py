"""
Content codings through the proxy, against a real upstream on a socket, on every upstream transport: the upstream is
asked only for codings HARP decodes, and a response in another coding reaches the client as sent (#1178).
"""

import asyncio
import gzip
import logging
import zlib
from contextlib import asynccontextmanager

import httpx
import pytest
from hypercorn.asyncio import serve
from hypercorn.config import Config
from multidict import CIMultiDict

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.http import HttpRequest
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.proxy.events import EVENT_TRANSACTION_MESSAGE
from harp_apps.proxy.tests.test_upstream_transports import RecordedResponses, cached, controller_for, read_all

PLAIN = b"plain text " * 100
OPAQUE = b"\x1b\x00\x00bytes HARP cannot read\xff"


def encoded_reply(coding: str, body: bytes, *headers: str) -> bytes:
    lines = ["HTTP/1.1 200 OK", f"Content-Encoding: {coding}", f"Content-Length: {len(body)}", *headers]
    return "\r\n".join(lines).encode() + b"\r\n\r\n" + body


class RecordedRequests:
    """Keeps the requests a controller records."""

    def __init__(self):
        self.recorded = []

    async def adispatch(self, event_id, event=None):
        if event_id == EVENT_TRANSACTION_MESSAGE and isinstance(event.message, HttpRequest):
            self.recorded.append(event.message)
        return event


@asynccontextmanager
async def served(controller):
    """The controller behind the ASGI server HARP runs, on a socket."""
    kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    port, shutdown = get_available_network_port(), asyncio.Event()
    config = Config()
    config.bind = [f"127.0.0.1:{port}"]
    config.errorlog = logging.getLogger("hypercorn.error")
    server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
    try:
        await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
        yield f"http://127.0.0.1:{port}/"
    finally:
        shutdown.set()
        await server


@pytest.fixture(params=TRANSPORT_TYPES)
async def transport(request):
    transport = transport_class(request.param)()
    yield transport
    await transport.aclose()


def accept_encoding(*values) -> HttpRequest:
    return HttpRequest(headers=CIMultiDict([("Accept-Encoding", value) for value in values]))


def sent_accept_encoding(raw_request: bytes) -> list[str]:
    head = raw_request.partition(b"\r\n\r\n")[0].decode("latin-1")
    lines = [line.partition(":") for line in head.split("\r\n")[1:]]
    return [value.strip() for name, _, value in lines if name.lower() == "accept-encoding"]


@pytest.mark.parametrize(
    ["client", "upstream"],
    [
        ([], "gzip, deflate"),
        (["gzip, br"], "gzip"),
        (["br"], "identity"),
        (["gzip, deflate, br, zstd"], "gzip, deflate"),
        (["*"], "gzip, deflate"),
        (["br;q=1, *;q=0.5"], "gzip;q=0.5, deflate;q=0.5"),
        (["gzip;q=0, *"], "deflate"),
        (["*;q=0, gzip"], "gzip"),
        (["gzip;q=0"], "identity"),
        (["identity;q=0"], "identity"),
        (["gzip, identity;q=0"], "gzip"),
        (["identity, gzip;q=0.1"], "identity, gzip;q=0.1"),
        (["X-GZip ; Q=0.8"], "gzip;q=0.8"),
        (["x-gzip;q=0, *"], "deflate"),
        (["gzip;q=oops"], "identity"),
        ([""], "identity"),
        (["br", "gzip;q=0.5", "zstd, deflate"], "gzip;q=0.5, deflate"),
        (["gzip;\tq=0.5"], "gzip;q=0.5"),
        (["gzip\t;q=0.5"], "gzip;q=0.5"),
        (["br,\tgzip\t;\tq\t=\t0.5"], "gzip;q=0.5"),
        (["gzip;\tq=0, *"], "deflate"),
    ],
)
async def test_the_upstream_is_only_asked_for_codings_harp_decodes(transport, client, upstream):
    async with RawServer() as server:
        controller = controller_for(server.url, transport)

        await read_all(await controller(accept_encoding(*client)))

        assert sent_accept_encoding(server.requests[0]) == [upstream]


# more codings than HARP would decode, in lists it does not decode anyway
LONG_LISTS = ["br, br, br, br, br", "gzip,identity,identity,identity,br"]


@pytest.mark.parametrize("coding", ["br", "zstd", "compress", "gzip, br", "br, gzip", *LONG_LISTS])
async def test_a_coding_harp_does_not_decode_passes_through_with_its_header(transport, coding):
    async with RawServer(encoded_reply(coding, OPAQUE)) as server:
        recorded = RecordedResponses()
        controller = controller_for(server.url, transport, dispatcher=recorded)

        response = await controller(accept_encoding("gzip, br"))

        assert await read_all(response) == OPAQUE
        assert response.headers["content-encoding"] == coding
        assert response.headers.get("content-length", str(len(OPAQUE))) == str(len(OPAQUE))
        # recorded as the client received it, with the request as the client sent it
        assert recorded.recorded[0].body == OPAQUE
        assert recorded.recorded[0].headers["content-encoding"] == coding


async def test_content_codings_sent_on_several_lines_are_all_passed_on(transport):
    reply = encoded_reply("gzip", OPAQUE).replace(b"gzip\r\n", b"gzip\r\nContent-Encoding: br\r\n")
    async with RawServer(reply) as server:
        controller = controller_for(server.url, transport)

        response = await controller(HttpRequest())

        assert await read_all(response) == OPAQUE
        assert response.headers.getall("content-encoding") == ["gzip, br"]


@pytest.mark.parametrize(
    ["coding", "encode"],
    [
        ("gzip", gzip.compress),
        ("x-gzip", gzip.compress),
        ("X-Gzip", gzip.compress),
        ("deflate", zlib.compress),
        ("identity", bytes),
    ],
)
async def test_a_coding_harp_decodes_is_sent_decoded_without_its_header(transport, coding, encode):
    async with RawServer(encoded_reply(coding, encode(PLAIN))) as server:
        recorded = RecordedResponses()
        controller = controller_for(server.url, transport, dispatcher=recorded)

        response = await controller(HttpRequest())

        assert await read_all(response) == PLAIN
        assert "content-encoding" not in response.headers
        assert "content-length" not in response.headers
        assert recorded.recorded[0].body == PLAIN


@pytest.mark.parametrize(["coding", "sent"], [("br", "br"), ("gzip", None)])
@pytest.mark.parametrize(
    ["method", "status"], [("HEAD", "200 OK"), ("GET", "304 Not Modified")], ids=["head", "not-modified"]
)
async def test_a_response_without_a_body_names_the_coding_like_one_with_it(transport, method, status, coding, sent):
    reply = f"HTTP/1.1 {status}\r\nContent-Encoding: {coding}\r\nContent-Length: 40\r\n\r\n".encode()
    async with RawServer(reply) as server:
        controller = controller_for(server.url, transport)

        response = await controller(HttpRequest(method=method))

        assert await read_all(response) == b""
        assert response.headers.get("content-encoding") == sent
        assert "content-length" not in response.headers


async def test_too_many_codings_harp_decodes_are_a_decoding_error(transport):
    async with RawServer(encoded_reply("gzip, identity, identity, identity, identity", gzip.compress(PLAIN))) as server:
        controller = controller_for(server.url, transport)

        response = await controller(HttpRequest())

        with pytest.raises(httpx.DecodingError, match="Too many content codings"):
            await read_all(response)


@pytest.mark.parametrize("coding", ["br", "gzip", *LONG_LISTS])
async def test_a_cache_hit_answers_like_the_miss(transport, coding):
    decoded = coding == "gzip"
    body = gzip.compress(PLAIN) if decoded else OPAQUE
    reply = encoded_reply(coding, body, "Cache-Control: max-age=300")
    async with RawServer(reply) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        responses = [await controller(accept_encoding("gzip, br")) for _ in range(2)]
        bodies = [await read_all(response) for response in responses]

        assert responses[1].headers["x-cache"] == "HIT"
        assert bodies == [PLAIN if decoded else OPAQUE] * 2
        assert [r.headers.get("content-encoding") for r in responses] == [None if decoded else coding] * 2
        assert [sent_accept_encoding(request) for request in server.requests] == [["gzip"]]


async def test_the_recorded_request_keeps_what_the_client_sent(transport):
    async with RawServer() as server:
        recorded = RecordedRequests()
        controller = controller_for(server.url, transport, dispatcher=recorded)

        await read_all(await controller(accept_encoding("br", "gzip")))

        assert recorded.recorded[0].headers.getall("accept-encoding") == ["br", "gzip"]


@pytest.mark.parametrize("coding", ["br", "gzip, br", *LONG_LISTS])
async def test_a_real_client_receives_what_the_upstream_encoded(transport, coding):
    async with RawServer(encoded_reply(coding, OPAQUE)) as server:
        async with served(controller_for(server.url, transport)) as url, httpx.AsyncClient() as client:
            async with client.stream("GET", url, headers={"Accept-Encoding": "br, gzip"}) as response:
                body = b"".join([chunk async for chunk in response.aiter_raw()])

        assert body == OPAQUE
        assert response.headers["content-encoding"] == coding
        assert response.headers.get("content-length", str(len(OPAQUE))) == str(len(OPAQUE))
        assert sent_accept_encoding(server.requests[0]) == ["gzip"]
