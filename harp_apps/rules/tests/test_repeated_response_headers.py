"""
Response rules over a header the upstream sends on several lines, and over one it sends once (#1589): at the remote
level (below the cache) and at the proxy level, on a miss then on what follows it.
"""

import httpx
import pytest
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.tests.test_upstream_transports import cached, controller_for, read_all
from harp_apps.rules.models.rulesets import RuleSet
from harp_apps.rules.subscribers import RulesSubscriber

REPLY = (
    b"HTTP/1.1 200 OK\r\nCache-Control: max-age=300\r\nLink: </a>\r\nLink: </b>\r\nX-One: one\r\n"
    b"Content-Length: 2\r\n\r\nok"
)


async def answers(level: str, script: str, *, use_cache: bool) -> list:
    """The headers of two responses of a proxy running ``script`` at ``level``."""
    dispatcher = AsyncEventDispatcher()
    rules = RuleSet()
    rules.add({"api": {"*": {level: script}}})
    RulesSubscriber(rules).subscribe(dispatcher)
    transport = AsyncFilterableTransport(httpx.AsyncHTTPTransport(), dispatcher)
    client = cached(transport) if use_cache else httpx.AsyncClient(transport=transport)

    async with RawServer(REPLY) as server:
        controller = controller_for(server.url, transport, client=client, dispatcher=dispatcher)
        responses = []
        for _ in range(2):
            response = await controller(HttpRequest())
            await read_all(response)
            responses.append(response.headers)
    return responses


LEVELS = ["on_remote_response", "on_response"]


@pytest.mark.parametrize("use_cache", [False, True], ids=["without-cache", "with-cache"])
@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize(
    ["script", "name", "expected"],
    [
        ("response.headers['x-read'] = response.headers.get('X-One')", "x-read", ["one"]),
        ("response.headers['X-One'] = 'two'", "x-one", ["two"]),
        ("del response.headers['X-One']", "x-one", []),
        ("response.headers['x-added'] = 'yes'", "x-added", ["yes"]),
        ("response.headers['link'] = '</c>'", "link", ["</c>"]),
        ("del response.headers['LINK']", "link", []),
    ],
    ids=["read", "replace", "delete", "add", "replace-repeated", "delete-repeated"],
)
async def test_a_rule_changes_the_header_it_names_and_nothing_stale_is_left(level, use_cache, script, name, expected):
    for headers in await answers(level, script, use_cache=use_cache):
        assert headers.getall(name, []) == expected
        if name != "link":
            assert headers.getall("link") == ["</a>", "</b>"]


@pytest.mark.parametrize("use_cache", [False, True], ids=["without-cache", "with-cache"])
async def test_a_proxy_level_rule_adds_a_line_to_a_repeated_header(use_cache):
    for headers in await answers("on_response", "response.headers.add('Link', '</c>')", use_cache=use_cache):
        assert headers.getall("link") == ["</a>", "</b>", "</c>"]


@pytest.mark.parametrize("use_cache", [False, True], ids=["without-cache", "with-cache"])
async def test_a_proxy_level_rule_reads_the_lines_of_a_repeated_header(use_cache):
    script = "response.headers['x-read'] = response.headers['link'] + ' ' + str(len(response.headers.getall('link')))"
    for headers in await answers("on_response", script, use_cache=use_cache):
        assert headers.getall("x-read") == ["</a> 2"]
