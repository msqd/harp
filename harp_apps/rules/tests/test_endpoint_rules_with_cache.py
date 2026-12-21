"""Endpoint-scoped remote rules apply the same with the http cache in front of the http client or not (#1870).

A rule runs when a request actually leaves: on a miss and on a revalidation, never on a hit."""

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

FRESH = b"HTTP/1.1 200 OK\r\nCache-Control: max-age=3600\r\nContent-Length: 2\r\n\r\nok"
# Stored and already stale: the next use is a conditional request, answered 304.
VALIDATED = b'HTTP/1.1 200 OK\r\nCache-Control: max-age=0\r\nETag: "v1"\r\nContent-Length: 2\r\n\r\nok'
NOT_MODIFIED = b'HTTP/1.1 304 Not Modified\r\nETag: "v1"\r\n\r\n'

REQUEST_RULE = "request.headers['x-rule'] = 'applied'"
RESPONSE_RULE = "response.headers['x-answer-rule'] = 'applied'"

ENDPOINT_REQUEST_RULES = {"api": {"*": {"on_remote_request": REQUEST_RULE}}}
GLOBAL_REQUEST_RULES = {"*": {"*": {"on_remote_request": REQUEST_RULE}}}
ENDPOINT_RESPONSE_RULES = {"api": {"*": {"on_remote_response": RESPONSE_RULE}}}
GLOBAL_RESPONSE_RULES = {"*": {"*": {"on_remote_response": RESPONSE_RULE}}}


def _transport(cached: bool, rules: dict) -> httpx.AsyncBaseTransport:
    dispatcher = AsyncEventDispatcher()
    ruleset = RuleSet()
    ruleset.add(rules)
    RulesSubscriber(ruleset).subscribe(dispatcher)
    transport = AsyncFilterableTransport(httpx.AsyncHTTPTransport(), dispatcher)
    if not cached:
        return transport
    return AsyncCacheTransport(
        next_transport=transport,
        storage=AsyncStorage(MemoryBlobStorage()),
        policy=SpecificationPolicy(cache_options=CacheOptions(shared=True, supported_methods=["GET", "HEAD"])),
    )


async def _send(rules: dict, cached: bool, *replies: bytes, times: int = 2):
    """Send ``times`` requests through endpoint ``api``; return what the upstream received and the responses."""
    responses = []
    async with RawServer(*replies) as server, httpx.AsyncClient(transport=_transport(cached, rules)) as client:
        adapter = HttpClientProxyAdapter(client, extensions={"endpoint": "api"})
        for _ in range(times):
            request = HttpRequest(method="GET", path="/", headers={}, body=b"")
            await request.aread()
            response = await adapter.send(request, server.url)
            await response.aread()
            await response.aclose()
            responses.append(response)
        sent = [raw.lower() for raw in server.requests]
    return sent, responses


@pytest.mark.parametrize("cached", [False, True], ids=["without-cache", "with-cache"])
@pytest.mark.parametrize("rules", [ENDPOINT_REQUEST_RULES, GLOBAL_REQUEST_RULES], ids=["endpoint", "global"])
async def test_on_remote_request_rule_applies_on_a_miss_and_a_revalidation(rules, cached):
    sent, _ = await _send(rules, cached, VALIDATED, NOT_MODIFIED)

    assert len(sent) == 2
    if cached:
        assert b'if-none-match: "v1"' in sent[1]
    assert all(b"x-rule: applied" in raw for raw in sent)


async def test_on_remote_request_rule_runs_on_a_miss_and_not_on_a_hit():
    sent, _ = await _send(ENDPOINT_REQUEST_RULES, True, FRESH)

    assert len(sent) == 1
    assert b"x-rule: applied" in sent[0]


@pytest.mark.parametrize("cached", [False, True], ids=["without-cache", "with-cache"])
@pytest.mark.parametrize("rules", [ENDPOINT_RESPONSE_RULES, GLOBAL_RESPONSE_RULES], ids=["endpoint", "global"])
async def test_on_remote_response_rule_applies_on_a_miss(rules, cached):
    _, responses = await _send(rules, cached, FRESH, times=1)

    assert responses[0].headers["x-answer-rule"] == "applied"
