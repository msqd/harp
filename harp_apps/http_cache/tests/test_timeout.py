"""``http_client.timeout`` still applies upstream when the cache is in front of the transport (#1891)."""

import asyncio
import time

import httpx
import pytest
from hishel import CacheOptions, SpecificationPolicy

from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

TIMEOUT = 1


class SilentServer:
    """A real socket that reads a request and never answers it."""

    async def _handle(self, reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            await asyncio.sleep(10)
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError):
            pass
        finally:
            writer.close()

    async def __aenter__(self):
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *exc):
        self._server.close()
        self._server.close_clients()
        await self._server.wait_closed()


class StaleThenReal(httpx.AsyncBaseTransport):
    """Answers the first request with a stale, ETagged response; the next ones go to the real transport."""

    def __init__(self, real: httpx.AsyncBaseTransport):
        self.real = real
        self.first = True

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.first:
            self.first = False
            return httpx.Response(200, headers={"cache-control": "max-age=0", "etag": '"v1"'}, content=b"old")
        return await self.real.handle_async_request(request)


async def _name_endpoint(request: httpx.Request) -> None:
    request.extensions["harp"] = {"endpoint": "api"}


@pytest.mark.parametrize("scenario", ["cacheable", "no-store", "revalidation"])
async def test_silent_upstream_times_out(scenario):
    real = httpx.AsyncHTTPTransport()
    upstream = StaleThenReal(real) if scenario == "revalidation" else real
    cache = AsyncCacheTransport(
        next_transport=upstream,
        storage=AsyncStorage(MemoryBlobStorage()),
        policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
    )
    headers = {"cache-control": "no-store"} if scenario == "no-store" else {}
    try:
        async with SilentServer() as server:
            async with httpx.AsyncClient(
                transport=cache, timeout=TIMEOUT, event_hooks={"request": [_name_endpoint]}
            ) as client:
                if scenario == "revalidation":
                    assert (await client.get(server.url + "/slow")).content == b"old"
                started = time.monotonic()
                with pytest.raises(httpx.TimeoutException):
                    await client.get(server.url + "/slow", headers=headers)
                assert time.monotonic() - started < TIMEOUT + 1.5
    finally:
        await real.aclose()
