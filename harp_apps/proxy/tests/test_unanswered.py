"""
An upstream that never gives its final answer holds a request, and its connection, no longer than the read timeout:
through a real server, on every upstream transport.
"""

import asyncio
from contextlib import asynccontextmanager

import pytest

from harp_apps.http_client.tests.raw_server import OK
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES
from harp_apps.proxy.constants import DOWN
from harp_apps.proxy.settings.remote import Remote
from harp_apps.proxy.tests.test_expect import MAX_CONNECTIONS, exchange, message, proxy

EARLY_HINTS = b"HTTP/1.1 103 Early Hints\r\nLink: </a.css>\r\n\r\n"
READ_TIMEOUT = 0.5


@pytest.fixture(params=TRANSPORT_TYPES)
def transport_type(request):
    return request.param


@asynccontextmanager
async def silent_upstream(first: bytes):
    """Sends that to a request carrying a body, then nothing, and does not read the body. It answers the others."""
    writers = []

    async def handle(reader, writer):
        writers.append(writer)
        try:
            while b"content-length: 0" in (await reader.readuntil(b"\r\n\r\n")).lower():
                writer.write(OK)
            writer.write(first)
            await asyncio.Event().wait()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    finally:
        server.close()
        for writer in writers:
            writer.transport.abort()
        await server.wait_closed()


@pytest.fixture(params=["interim", "unread-body"])
def unanswered(request):
    """What the upstream sends, and the request it never answers."""
    if request.param == "interim":
        return EARLY_HINTS, message(b"Connection: close")
    return b"", message(b"Connection: close", body=b"x" * 20 * 1024 * 1024)


async def test_a_request_never_answered_is_a_504_counted_for_liveness(transport_type, unanswered):
    first, request = unanswered
    async with silent_upstream(first) as url:
        remote = Remote.from_settings_dict({"endpoints": [{"url": url}], "liveness": {"type": "naive"}})
        async with proxy(url, transport_type, remote=remote, timeout=READ_TIMEOUT) as port:
            answer = await exchange(port, request)

    assert answer.startswith(b"HTTP/1.1 504")
    assert remote[url].status == DOWN


async def test_the_pool_is_free_after_clients_never_answered_left(transport_type, unanswered):
    first, request = unanswered

    async def leave():
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(request)
        await writer.drain()
        await asyncio.sleep(0.2)
        writer.close()

    async with silent_upstream(first) as url:
        async with proxy(url, transport_type, timeout=READ_TIMEOUT) as port:
            await asyncio.gather(*(leave() for _ in range(2 * MAX_CONNECTIONS)))
            await asyncio.sleep(3 * READ_TIMEOUT)  # two rounds in the pool
            answer = await exchange(port, message(b"Connection: close", body=b""))

    assert answer.startswith(b"HTTP/1.1 200")
