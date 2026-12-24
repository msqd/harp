"""A request with a control character in a header is refused with a 400 and never counts against the upstream (#1843).

Through a real server (Hypercorn and the ASGI kernel), a raw client and a raw origin on a socket.
"""

import asyncio
import contextlib

import httpx
import pytest
from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import DataReceived, ResponseReceived, StreamEnded
from hishel import CacheOptions, SpecificationPolicy
from hypercorn.asyncio import serve
from hypercorn.config import Config
from structlog.testing import capture_logs
from whistle import AsyncEventDispatcher

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_cache.settings import PurgeSettings
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.aiohttp_transport import AiohttpTransport
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.constants import DOWN
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.events import EVENT_FILTER_PROXY_REQUEST
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

#: What Hypercorn lets through of the control characters: it refuses NUL, CR and LF itself (and VT, FF on HTTP/1.1).
HTTP1_CONTROL_CHARACTERS = [*range(0x01, 0x09), *range(0x0E, 0x20), 0x7F]
HTTP2_CONTROL_CHARACTERS = [*HTTP1_CONTROL_CHARACTERS, 0x0B, 0x0C]

TRANSPORTS = {"aiohttp": AiohttpTransport, "httpx": httpx.AsyncHTTPTransport}


@pytest.fixture(params=list(TRANSPORTS))
def transport(request):
    return request.param


@contextlib.asynccontextmanager
async def proxy(
    url,
    transport="aiohttp",
    *,
    liveness="naive",
    dispatcher=None,
    cache=True,
    client_dispatcher=None,
    bottom=None,
    storage=None,
    break_on=None,
    egress_proxy=None,
    chain=None,
    purge=False,
):
    """HARP in front of ``url``: yields the port it listens on and its remote.

    The http client is the one HARP builds: the cache (unless ``cache`` is off), then the client filters, then the
    transport (``bottom`` stands in for it). ``client_dispatcher`` holds the ``on_remote_*`` filters. With an
    ``egress_proxy`` (``http_client.arguments.proxy``), httpx sends through a transport of its own instead. ``chain`` stands in for the client filters and the transport.
    """
    settings = {"endpoints": [{"url": url}], "liveness": {"type": liveness}}
    if break_on:
        settings["break_on"] = break_on
    remote = Remote.from_settings_dict(settings)
    chain = chain or AsyncFilterableTransport(
        bottom or TRANSPORTS[transport](), client_dispatcher or AsyncEventDispatcher()
    )
    if cache:
        chain = AsyncCacheTransport(
            next_transport=chain,
            storage=storage or AsyncStorage(MemoryBlobStorage()),
            purge=PurgeSettings(enabled=purge, allow=["127.0.0.1"]),
            policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
        )
    async with httpx.AsyncClient(transport=chain, timeout=5, proxy=egress_proxy) as client:
        controller = HttpProxyController(remote, http_client=client, name="api", dispatcher=dispatcher)
        kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
        await ASGICommunicator(kernel).asgi_lifespan_startup()
        shutdown, port = asyncio.Event(), get_available_network_port()
        config = Config()
        config.bind = [f"127.0.0.1:{port}"]
        server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
        await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
        try:
            yield port, remote
        finally:
            shutdown.set()
            await server


async def get(port, *headers: bytes, method: bytes = b"GET") -> tuple[int, bytes]:
    """The status and body answered to a request carrying these raw header lines."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"\r\n".join((method + b" / HTTP/1.1", b"Host: x", b"Connection: close", *headers, b"", b"")))
    answer = await asyncio.wait_for(reader.read(), timeout=10)
    writer.close()
    head, _, body = answer.partition(b"\r\n\r\n")
    return int(head.split()[1]), body


async def get_http2(port, name: bytes = b"x-other", value: bytes = b"ok", path: bytes = b"/") -> tuple[int, bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    h2 = H2Connection(
        H2Configuration(client_side=True, validate_outbound_headers=False, normalize_outbound_headers=False)
    )
    h2.initiate_connection()
    request = [(b":method", b"GET"), (b":path", path), (b":scheme", b"http"), (b":authority", b"x"), (name, value)]
    h2.send_headers(1, request, end_stream=True)
    writer.write(h2.data_to_send())
    status, body, ended = 0, b"", False
    while not ended:
        data = await asyncio.wait_for(reader.read(65535), timeout=10)
        assert data, "connection closed before the answer"
        for event in h2.receive_data(data):
            if isinstance(event, ResponseReceived):
                status = int(dict(event.headers)[b":status"])
            elif isinstance(event, DataReceived):
                body += event.data
            elif isinstance(event, StreamEnded):
                ended = True
        writer.write(h2.data_to_send())
    writer.close()
    return status, body


def status_of(remote):
    (endpoint,) = remote.endpoints
    return endpoint.status


@pytest.mark.parametrize("code", HTTP1_CONTROL_CHARACTERS, ids=hex)
async def test_a_control_character_in_a_header_value_is_refused_before_the_upstream(code, transport):
    async with RawServer() as origin, proxy(origin.url, transport) as (port, remote):
        status, body = await get(port, b"x-other: se" + bytes([code]) + b"cret")

        assert status == 400
        assert b"Bad Request (header 'x-other' holds a control character)" in body
        assert origin.requests == []
        assert status_of(remote) != DOWN


@pytest.mark.parametrize("code", HTTP2_CONTROL_CHARACTERS, ids=hex)
async def test_a_control_character_in_an_http2_header_value_is_refused(code):
    async with RawServer() as origin, proxy(origin.url) as (port, remote):
        status, body = await get_http2(port, b"x-other", b"se" + bytes([code]) + b"cret")

        assert status == 400
        assert b"Bad Request (header 'x-other' holds a control character)" in body
        assert origin.requests == []
        assert status_of(remote) != DOWN


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param([b"x-request-id: a\x1bb"], id="x-request-id, rewritten"),
        pytest.param([b"Keep-Alive: a\x1bb"], id="hop-by-hop"),
        pytest.param([b"Proxy-Authorization: a\x1bb"], id="proxy-authorization"),
        pytest.param([b"x-harp-team: a\x1bb"], id="client tag, consumed"),
        pytest.param([b"Connection: x-other", b"x-other: a\x1bb"], id="named by Connection"),
        pytest.param([b"x-other: ok", b"x-other: a\x1bb", b"x-other: ok"], id="one bad line of several"),
    ],
)
async def test_every_header_received_is_checked_the_dropped_ones_included(lines):
    async with RawServer() as origin, proxy(origin.url) as (port, _):
        status, body = await get(port, *lines)

        assert status == 400
        assert b"holds a control character" in body
        assert b"a\x1bb" not in body
        assert origin.requests == []


#: What h2 lets through of the names which are no token: it refuses the others itself, closing the connection.
INVALID_HTTP2_NAMES = [b"x(", b'"x"', b"x@y"]


@pytest.mark.parametrize("liveness, requests", [("naive", 1), ("leaky", 12)])
@pytest.mark.parametrize("name", INVALID_HTTP2_NAMES, ids=repr)
async def test_a_header_name_which_is_no_token_is_refused_and_never_counts(name, liveness, requests, transport):
    async with RawServer() as origin, proxy(origin.url, transport, liveness=liveness) as (port, remote):
        for _ in range(requests):
            status, body = await get_http2(port, name, b"secret")

            assert status == 400
            assert f"Bad Request (invalid header name {ascii(name.decode('latin-1'))})".encode() in body

        assert origin.requests == []
        assert status_of(remote) != DOWN


async def test_every_character_of_a_token_is_accepted_in_a_header_name(transport):
    async with RawServer() as origin, proxy(origin.url, transport) as (port, _):
        for name in [b"x!", b"x!#$%&'*+-.^_`|~09az"]:
            assert (await get_http2(port, name))[0] == 200
            assert b"\r\n" + name + b": ok\r\n" in origin.requests[-1].lower()


@pytest.mark.parametrize("value", [b"a\tb", b"caf\xc3\xa9", b"a\x80b\xffc"], ids=["tab", "utf-8", "obs-text"])
async def test_tab_and_bytes_above_0x7f_are_forwarded_as_before(value, transport):
    # only the start of the value is compared: how each transport writes bytes above 0x7f is not this test's subject
    async with RawServer() as origin, proxy(origin.url, transport) as (port, _):
        status, _ = await get(port, b"x-other: " + value)

        assert status == 200
        assert b"\r\nx-other: " + value[:1] in origin.requests[0]


async def test_the_refusal_is_logged_with_the_header_name_and_neither_value_nor_traceback():
    async with RawServer() as origin, proxy(origin.url) as (port, _):
        with capture_logs() as logs:
            await get(port, b"x-other: se\x1bcret")

    assert any("header 'x-other' holds a control character" in entry["event"] for entry in logs)
    assert "cret" not in repr(logs)
    assert not any(entry.get("exc_info") or entry["log_level"] in ("error", "critical") for entry in logs)


@pytest.mark.parametrize("liveness, requests", [("naive", 1), ("leaky", 12)])
async def test_refused_requests_leave_the_endpoint_up(liveness, requests, transport):
    async with RawServer() as origin, proxy(origin.url, transport, liveness=liveness) as (port, remote):
        for _ in range(requests):
            assert (await get(port, b"x-other: a\x01b"))[0] == 400

        assert status_of(remote) != DOWN
        assert (await get(port))[0] == 200


def a_rule_setting_a_bad_header():
    async def set_header(event):
        event.request.headers["x-rule"] = "se\ncret"

    dispatcher = AsyncEventDispatcher()
    dispatcher.add_listener(EVENT_FILTER_PROXY_REQUEST, set_header)
    return dispatcher


@pytest.mark.parametrize("liveness, requests", [("naive", 1), ("leaky", 12)])
async def test_a_request_the_transport_refuses_to_send_never_counts(liveness, requests, transport):
    dispatcher = a_rule_setting_a_bad_header()
    async with (
        RawServer() as origin,
        proxy(origin.url, transport, liveness=liveness, dispatcher=dispatcher) as (port, remote),
    ):
        for _ in range(requests):
            assert (await get(port))[0] == 500

        assert origin.requests == []
        assert status_of(remote) != DOWN


@pytest.mark.parametrize("reply", [b"", b"garbage\r\n\r\n"], ids=["network error", "remote protocol error"])
async def test_an_upstream_failing_still_counts(reply, transport):
    async with RawServer(reply) as origin, proxy(origin.url, transport) as (port, remote):
        status, _ = await get(port)

        assert status in (502, 503)
        assert status_of(remote) == DOWN


async def test_an_unreachable_upstream_still_counts(transport):
    async with proxy(f"http://127.0.0.1:{get_available_network_port()}", transport) as (port, remote):
        status, _ = await get(port)

        assert status == 503
        assert status_of(remote) == DOWN


async def bare_kernel():
    """The ASGI kernel without a server, for what Hypercorn refuses itself: a client of it, and its remote."""
    remote = Remote.from_settings_dict({"endpoints": [{"url": "http://127.0.0.1:9/"}], "liveness": {"type": "naive"}})
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient(), name="api")
    communicator = ASGICommunicator(ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller)))
    await communicator.asgi_lifespan_startup()
    return communicator, remote


@pytest.mark.parametrize("code", [0x00, 0x0A, 0x0D], ids=hex)
async def test_nul_cr_and_lf_are_refused_should_a_server_let_them_through(code):
    communicator, _ = await bare_kernel()

    response = await communicator.http_get("/", headers=[(b"x-other", b"a" + bytes([code]) + b"b")])

    assert response["status"] == 400
    assert b"header 'x-other' holds a control character" in response["body"]


@pytest.mark.parametrize("name", [b"x(", b"x y", b"", b"caf\xc3\xa9", b"x\x80", b"x-\x1b", b"x\n"], ids=repr)
async def test_a_name_which_is_no_token_is_refused_should_a_server_let_it_through(name):
    communicator, remote = await bare_kernel()

    response = await communicator.http_get("/", headers=[(name, b"secret")])

    # escaped: it ends up in the logs
    assert response["status"] == 400
    assert response["body"] == f"Bad Request (invalid header name {ascii(name.decode('latin-1'))})".encode()
    assert status_of(remote) != DOWN
