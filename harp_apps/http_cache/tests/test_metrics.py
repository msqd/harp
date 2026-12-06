"""The cache counts its lookups and its failed writes (#1313)."""

import httpx
from hishel import CacheOptions, SpecificationPolicy
from prometheus_client import REGISTRY

from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.tests.test_storage_failure import FailingBlobStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

URL = "http://origin.test/item"


class Origin(httpx.AsyncBaseTransport):
    """``max-age=0`` with a validator: every second request is a stale entry, revalidated with a 304."""

    def __init__(self, cache_control="max-age=3600"):
        self.cache_control = cache_control

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        headers = {"cache-control": self.cache_control, "etag": '"v1"'}
        if "if-none-match" in request.headers:
            return httpx.Response(304, headers=headers)
        return httpx.Response(200, headers=headers, content=b"body")


def make_client(origin: httpx.AsyncBaseTransport, blobs=None) -> httpx.AsyncClient:
    async def name_endpoint(request: httpx.Request) -> None:
        request.extensions["harp"] = {"endpoint": "api"}

    transport = AsyncCacheTransport(
        next_transport=origin,
        storage=AsyncStorage(blobs or MemoryBlobStorage()),
        policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
    )
    return httpx.AsyncClient(transport=transport, event_hooks={"request": [name_endpoint]})


def lookups(result: str) -> float:
    return REGISTRY.get_sample_value("harp_http_cache_lookups_total", {"result": result}) or 0.0


def store_errors() -> float:
    return REGISTRY.get_sample_value("harp_http_cache_store_errors_total") or 0.0


async def test_miss_then_hit():
    miss, hit = lookups("miss"), lookups("hit")
    async with make_client(Origin()) as client:
        await client.get(URL)
        assert (lookups("miss"), lookups("hit")) == (miss + 1, hit)
        await client.get(URL)

    assert (lookups("miss"), lookups("hit")) == (miss + 1, hit + 1)


async def test_stale_entry_revalidated_counts_stale():
    stale, hit = lookups("stale"), lookups("hit")
    async with make_client(Origin("max-age=0")) as client:
        await client.get(URL)
        await client.get(URL)

    assert (lookups("stale"), lookups("hit")) == (stale + 1, hit)


async def test_unsafe_methods_are_not_lookups():
    before = (lookups("miss"), lookups("hit"), lookups("stale"))
    async with make_client(Origin()) as client:
        await client.post(URL)

    assert (lookups("miss"), lookups("hit"), lookups("stale")) == before


async def test_request_forbidding_storage_is_not_a_lookup():
    before = (lookups("miss"), lookups("hit"), lookups("stale"))
    async with make_client(Origin()) as client:
        await client.get(URL, headers={"cache-control": "no-store"})

    assert (lookups("miss"), lookups("hit"), lookups("stale")) == before


async def test_failed_store_is_counted():
    blobs = FailingBlobStorage()
    blobs.fail("put")
    before = store_errors()
    async with make_client(Origin(), blobs) as client:
        await client.get(URL)

    assert store_errors() == before + 1


async def test_successful_store_counts_no_error():
    before = store_errors()
    async with make_client(Origin()) as client:
        await client.get(URL)

    assert store_errors() == before


async def test_failed_update_is_counted():
    blobs = FailingBlobStorage()
    before = store_errors()
    async with make_client(Origin("max-age=0"), blobs) as client:
        await client.get(URL)
        blobs.fail("put")
        await client.get(URL)

    assert store_errors() == before + 1
