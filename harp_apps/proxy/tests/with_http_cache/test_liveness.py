"""A response served from the cache never reached the upstream: it says nothing of the endpoint's liveness."""

import httpx
import pytest
import respx
from hishel import CacheOptions, SpecificationPolicy

from harp.http import HttpRequest
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.proxy.constants import CHECKING
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

URL = "http://example.com/"


@pytest.mark.parametrize("status", [200, 404], ids=["success", "failure"])
@respx.mock
async def test_a_cached_response_counts_neither_as_success_nor_failure(status):
    route = respx.get(URL).mock(
        return_value=httpx.Response(status, content=b"hello", headers={"cache-control": "max-age=3600"})
    )
    remote = Remote.from_settings_dict(
        {"liveness": {"type": "naive"}, "endpoints": [{"url": URL}], "break_on": ["http_4xx"]}
    )
    controller = HttpProxyController(
        remote,
        http_client=httpx.AsyncClient(
            transport=AsyncCacheTransport(
                next_transport=httpx.AsyncHTTPTransport(),
                storage=AsyncStorage(MemoryBlobStorage()),
                policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
            )
        ),
        name="api",
    )

    assert await (await controller(HttpRequest(path="/"))).aread() == b"hello"
    remote.set_checking(URL)

    for _ in range(2):
        assert await (await controller(HttpRequest(path="/"))).aread() == b"hello"

    assert route.call_count == 1
    assert remote[URL].status == CHECKING
