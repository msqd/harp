"""An endpoint-scoped ``on_remote_request`` rule applies the same with the http cache in front of the http client or not,
on a miss and on a revalidation: the cache hands the proxy's ``harp`` extension (the endpoint) on to the request it
sends upstream."""

import httpx
import pytest
from hishel import CacheOptions, SpecificationPolicy
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.adapters import HttpClientProxyAdapter
from harp_apps.rules.models.rulesets import RuleSet
from harp_apps.rules.subscribers import RulesSubscriber
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

# Stored and already stale: the next use is a conditional request, answered 304.
VALIDATED = b'HTTP/1.1 200 OK\r\nCache-Control: max-age=0\r\nETag: "v1"\r\nContent-Length: 2\r\n\r\nok'
NOT_MODIFIED = b'HTTP/1.1 304 Not Modified\r\nETag: "v1"\r\n\r\n'


def _transport(cached: bool) -> httpx.AsyncBaseTransport:
    dispatcher = AsyncEventDispatcher()
    rules = RuleSet()
    rules.add({"api": {"*": {"on_remote_request": "request.headers['x-rule'] = 'applied'"}}})
    RulesSubscriber(rules).subscribe(dispatcher)
    transport = AsyncFilterableTransport(httpx.AsyncHTTPTransport(), dispatcher)
    if not cached:
        return transport
    return AsyncCacheTransport(
        next_transport=transport,
        storage=AsyncStorage(MemoryBlobStorage()),
        policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
    )


@pytest.mark.parametrize("cached", [False, True], ids=["without-cache", "with-cache"])
async def test_an_endpoint_scoped_remote_request_rule_applies_on_a_miss_and_a_revalidation(cached):
    async with RawServer(VALIDATED, NOT_MODIFIED) as server, httpx.AsyncClient(transport=_transport(cached)) as client:
        adapter = HttpClientProxyAdapter(client, extensions={"endpoint": "api"})
        for _ in range(2):
            request = HttpRequest(method="GET", path="/", headers={}, body=b"")
            await request.aread()
            response = await adapter.send(request, server.url)
            await response.aread()
            await response.aclose()
        sent = [raw.lower() for raw in server.requests]

    assert len(sent) == 2
    if cached:
        assert b'if-none-match: "v1"' in sent[1]
    assert all(b"x-rule: applied" in raw for raw in sent)
