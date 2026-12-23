"""A request body is not held in memory once the upstream has it, while its response is still being sent: a client
that does not read the response must not keep the body alive."""

import asyncio
import gc
import os

import httpx
import pytest
from hishel import SpecificationPolicy
from whistle import AsyncEventDispatcher

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

PART = 1024 * 1024
PARTS = 4
HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\nfirst"


def _client(transport_type: str, cache: bool) -> httpx.AsyncClient:
    transport = AsyncFilterableTransport(transport_class(transport_type)(), AsyncEventDispatcher())
    if cache:
        transport = AsyncCacheTransport(
            next_transport=transport, storage=AsyncStorage(MemoryBlobStorage()), policy=SpecificationPolicy()
        )
    return httpx.AsyncClient(transport=transport)


def _holders_of(token: bytes) -> list[type]:
    """The types of the objects holding a buffer as large as a part of the request body and carrying the token: the
    body of the request under test only, whatever large buffers other tests leave alive in the process."""
    return [
        type(holder)
        for holder in gc.get_objects()
        for referent in gc.get_referents(holder)
        if isinstance(referent, (bytes, bytearray, memoryview)) and len(referent) >= PART and token in bytes(referent)
    ]


@pytest.mark.parametrize("cache", [False, True], ids=["no-cache", "cache"])
@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_the_request_body_is_released_while_the_response_waits_for_the_client(transport_type, cache):
    gate = asyncio.Event()  # never set: the upstream response stays open
    async with RawServer((HEAD, b"second"), gate=gate) as upstream:
        controller = HttpProxyController(
            Remote.from_settings_dict({"endpoints": [{"url": upstream.url}]}),
            http_client=_client(transport_type, cache),
            name="api",
        )
        kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
        await ASGICommunicator(kernel).asgi_lifespan_startup()

        token = os.urandom(16)  # marks every part of this request's body
        messages = [
            {
                "type": "http.request",
                "body": token + bytes([65 + index]) * (PART - len(token)),
                "more_body": index < PARTS - 1,
            }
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
            upstream.requests.clear()  # the upstream's own copy
            gc.collect()

            assert _holders_of(token) == []
        finally:
            call.cancel()
            await asyncio.gather(call, return_exceptions=True)
            await controller.proxy.http_client.aclose()
