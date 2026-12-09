"""Behind the cache (the default stack), the request that goes upstream still carries what the proxy put on it under
the ``harp`` extension: the http client's debug log redacts what the transaction redacts, and the http client filter
event names the endpoint, on a miss and on a revalidation alike."""

from datetime import UTC, datetime

import httpx
import pytest
from hishel import CacheOptions, SpecificationPolicy
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp.models import Transaction
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.events import EVENT_FILTER_HTTP_CLIENT_REQUEST
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.test_transports_debug_log import debug_log
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.adapters import HttpClientProxyAdapter
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

API_KEY = "api-key-secret-value"
VISIBLE = "visible-trace-value"
# Stored and already stale: the next use is a conditional request, answered 304.
VALIDATED = b'HTTP/1.1 200 OK\r\nCache-Control: max-age=0\r\nETag: "v1"\r\nContent-Length: 2\r\n\r\nok'
NOT_MODIFIED = b'HTTP/1.1 304 Not Modified\r\nETag: "v1"\r\n\r\n'


async def _send_through_the_cache(transport_type, server, method, times):
    """Send the same request ``times`` times through proxy adapter, cache and filterable transport, as configured by
    default. Return the json debug log and the endpoint each http client filter event named."""
    endpoints = []

    async def remember_endpoint(event):
        endpoints.append(event.endpoint)

    dispatcher = AsyncEventDispatcher()
    dispatcher.add_listener(EVENT_FILTER_HTTP_CLIENT_REQUEST, remember_endpoint)
    cache = AsyncCacheTransport(
        next_transport=AsyncFilterableTransport(transport_class(transport_type)(), dispatcher),
        storage=AsyncStorage(MemoryBlobStorage()),
        policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
    )
    async with httpx.AsyncClient(transport=cache) as client:
        adapter = HttpClientProxyAdapter(client, extensions={"endpoint": "api"})
        with debug_log("json") as output:
            for _ in range(times):
                transaction = Transaction(type="http", started_at=datetime.now(UTC))
                transaction.redaction.headers.add("X-Api-Key")
                request = HttpRequest(
                    method=method, path="/", headers={"X-Api-Key": API_KEY, "X-Trace": VISIBLE}, body=b""
                )
                await request.aread()
                response = await adapter.send(request, server.url, transaction=transaction)
                await response.aread()
                await response.aclose()
    return output.getvalue(), endpoints


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_a_miss_keeps_the_transaction_redaction_and_the_endpoint(transport_type, method):
    async with RawServer() as server:
        logged, endpoints = await _send_through_the_cache(transport_type, server, method, 1)

    assert API_KEY not in logged
    assert VISIBLE in logged
    assert endpoints == ["api"]


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_a_revalidation_keeps_the_transaction_redaction_and_the_endpoint(transport_type):
    async with RawServer(VALIDATED, NOT_MODIFIED) as server:
        logged, endpoints = await _send_through_the_cache(transport_type, server, "GET", 2)
        revalidation = server.requests[1].lower()

    assert b'if-none-match: "v1"' in revalidation
    assert logged.count('"headers"') == 2
    assert API_KEY not in logged
    assert VISIBLE in logged
    assert endpoints == ["api", "api"]
