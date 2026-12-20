"""A request body is not held in memory once the upstream has it, while its response is still being sent: a client
that does not read the response must not keep the body alive."""

import asyncio
import gc

import httpx
import pytest
from hishel import SpecificationPolicy
from whistle import AsyncEventDispatcher

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

PART = 1024 * 1024
PARTS = 4
HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\nfirst"


class Upstream:
    """Reads a request, answers the start of a response, and keeps it open."""

    async def _handle(self, reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        length = next(
            int(line.split(b":")[1]) for line in head.lower().split(b"\r\n") if line.startswith(b"content-length")
        )
        await reader.readexactly(length)
        writer.write(HEAD)
        await writer.drain()
        self._writers.append(writer)

    async def __aenter__(self):
        self._writers = []
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *exc):
        self._server.close()
        for writer in self._writers:
            writer.transport.abort()
        await self._server.wait_closed()


def _client(cache: bool) -> httpx.AsyncClient:
    transport = AsyncFilterableTransport(httpx.AsyncHTTPTransport(), AsyncEventDispatcher())
    if cache:
        transport = AsyncCacheTransport(
            next_transport=transport, storage=AsyncStorage(MemoryBlobStorage()), policy=SpecificationPolicy()
        )
    return httpx.AsyncClient(transport=transport)


def _large_buffers() -> list[type]:
    """The types of the objects holding a buffer as large as a part of the request body."""
    return [
        type(holder)
        for holder in gc.get_objects()
        for referent in gc.get_referents(holder)
        if isinstance(referent, (bytes, bytearray, memoryview)) and len(referent) >= PART
    ]


@pytest.mark.parametrize("cache", [False, True], ids=["no-cache", "cache"])
async def test_the_request_body_is_released_while_the_response_waits_for_the_client(cache):
    async with Upstream() as upstream:
        controller = HttpProxyController(
            Remote.from_settings_dict({"endpoints": [{"url": upstream.url}]}),
            http_client=_client(cache),
            name="api",
        )
        kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
        await ASGICommunicator(kernel).asgi_lifespan_startup()

        messages = [
            {"type": "http.request", "body": bytes([65 + index]) * PART, "more_body": index < PARTS - 1}
            for index in range(PARTS)
        ]

        async def receive():
            if messages:
                return messages.pop(0)
            await asyncio.Event().wait()

        stuck = asyncio.Event()

        async def send(message):  # a client that never reads the body of the response
            if message["type"] == "http.response.body":
                stuck.set()
                await asyncio.Event().wait()

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [(b"content-length", str(PART * PARTS).encode())],
            "client": ("127.0.0.1", 1234),
            "server": ("127.0.0.1", 4000),
            "scheme": "http",
            "http_version": "1.1",
            "root_path": "",
        }
        call = asyncio.ensure_future(kernel(scope, receive, send))
        try:
            await asyncio.wait_for(stuck.wait(), 5)
            gc.collect()

            assert _large_buffers() == []
        finally:
            call.cancel()
            await asyncio.gather(call, return_exceptions=True)
            await controller.proxy.http_client.aclose()
