"""An origin answering 101 Switching Protocols without being asked gets a 502, through the real server.

HARP never forwards a client's ``Upgrade``, so an origin has nothing to switch to. Relaying its 101 gave the client a
bare 101 and Hypercorn logged a ``LocalProtocolError`` traceback. Whether the client sent ``Upgrade`` or not, the
answer is a 502 with one log line and no traceback; other 1xx answers and regular requests are unchanged.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
import pytest
from hypercorn.asyncio import serve
from hypercorn.config import Config
from structlog.testing import capture_logs
from whistle import AsyncEventDispatcher

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_client.tests.raw_server import OK, RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote

SWITCHING_PROTOCOLS = b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: x\r\nConnection: upgrade\r\n\r\n"
EARLY_HINTS = b"HTTP/1.1 103 Early Hints\r\nLink: </a.css>\r\n\r\n"


@asynccontextmanager
async def proxy(url, transport_type):
    transport = transport_class(transport_type)(limits=httpx.Limits(max_connections=2))
    client = httpx.AsyncClient(transport=AsyncFilterableTransport(transport, AsyncEventDispatcher()), timeout=2.0)
    remote = Remote.from_settings_dict({"endpoints": [{"url": url}]})
    controller = HttpProxyController(remote, http_client=client, name="api")
    kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    shutdown, port, config = asyncio.Event(), get_available_network_port(), Config()
    config.bind = [f"127.0.0.1:{port}"]
    config.graceful_timeout = 1
    config.errorlog = logging.getLogger("hypercorn.error")
    server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
    try:
        yield port
    finally:
        await client.aclose()
        shutdown.set()
        await asyncio.wait([server], timeout=3)


async def exchange(port, raw: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw)
    await writer.drain()
    try:
        return await asyncio.wait_for(reader.read(), timeout=5)
    finally:
        writer.close()


def request(*headers: bytes) -> bytes:
    return b"\r\n".join([b"GET / HTTP/1.1", b"Host: x", b"Connection: close", *headers]) + b"\r\n\r\n"


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
@pytest.mark.parametrize("upgrade", [b"Upgrade: whatever", None], ids=["client-upgrade", "no-upgrade"])
async def test_an_unrequested_101_is_a_502_with_one_log_line_and_no_traceback(transport_type, upgrade, caplog):
    raw = request(*([upgrade] if upgrade else []))
    async with RawServer(SWITCHING_PROTOCOLS) as origin, proxy(origin.url, transport_type) as port:
        with capture_logs() as logs, caplog.at_level(logging.DEBUG):
            answer = await exchange(port, raw)
            await asyncio.sleep(0.2)

    assert answer.startswith(b"HTTP/1.1 502"), answer
    assert b"Bad Gateway" in answer
    noisy = [
        entry for entry in logs if entry.get("log_level") in ("warning", "error", "critical") or entry.get("exc_info")
    ]
    assert len(noisy) == 1, noisy
    assert not any(record.exc_info or record.levelno >= logging.WARNING for record in caplog.records), caplog.records


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_an_upgrade_header_is_never_forwarded(transport_type):
    async with RawServer(OK) as origin, proxy(origin.url, transport_type) as port:
        answer = await exchange(port, request(b"Upgrade: websocket"))

    assert answer.startswith(b"HTTP/1.1 200"), answer
    assert b"upgrade" not in origin.requests[0].lower()


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_other_1xx_answers_and_regular_requests_are_unchanged(transport_type):
    async with RawServer((EARLY_HINTS, OK)) as origin, proxy(origin.url, transport_type) as port:
        answer = await exchange(port, request())

    assert answer.startswith(b"HTTP/1.1 200"), answer
    assert b"\r\nok\r\n" in answer, answer
