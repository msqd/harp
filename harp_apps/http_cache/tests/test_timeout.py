"""``http_client.timeout`` still applies upstream when the cache is in front of the transport (#1891)."""

import httpx
import pytest
from hishel import CacheOptions, SpecificationPolicy

from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
@pytest.mark.parametrize("headers", [{}, {"cache-control": "no-store"}], ids=["cacheable", "no-store"])
async def test_silent_upstream_times_out(transport_type, headers):
    async def name_endpoint(request: httpx.Request) -> None:
        request.extensions["harp"] = {"endpoint": "api"}

    upstream = transport_class(transport_type)()
    cache = AsyncCacheTransport(
        next_transport=upstream,
        storage=AsyncStorage(MemoryBlobStorage()),
        policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
    )
    async with RawServer(delay=10) as server:
        async with httpx.AsyncClient(transport=cache, timeout=1, event_hooks={"request": [name_endpoint]}) as client:
            with pytest.raises(httpx.TimeoutException):
                await client.get(server.url + "/slow", headers=headers)
    await upstream.aclose()
