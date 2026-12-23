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
from harp_apps.proxy.tests.test_content_coding import transport  # noqa: F401
from harp_apps.proxy.tests.test_upstream_transports import cached, controller_for, read_all
from harp_apps.rules.models.rulesets import RuleSet
from harp_apps.rules.subscribers import RulesSubscriber

REPLY = (
    b"HTTP/1.1 200 OK\r\nCache-Control: max-age=300\r\nLink: </a>\r\nLink: </b>\r\nX-One: one\r\n"
    b"Content-Length: 2\r\n\r\nok"
)


async def answers(level: str, script: str, *, use_cache: bool, reply=REPLY, transport=None) -> list:  # noqa: F811
    """The headers of two responses of a proxy running ``script`` at ``level``."""
    dispatcher = AsyncEventDispatcher()
    rules = RuleSet()
    rules.add({"api": {"*": {level: script}}})
    RulesSubscriber(rules).subscribe(dispatcher)
    transport = AsyncFilterableTransport(transport or httpx.AsyncHTTPTransport(), dispatcher)
    client = cached(transport) if use_cache else httpx.AsyncClient(transport=transport)

    async with RawServer(reply) as server:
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


LINES = {
    "Set-Cookie": ["session=1; Expires=Wed, 21 Oct 2037 07:28:00 GMT", "csrf=2"],
    "Vary": ["Origin", "Accept-Language"],
    "X-One": ["one"],
}
READ = "response.headers['x-read'] = "


@pytest.mark.parametrize("use_cache", [False, True], ids=["without-cache", "with-cache"])
@pytest.mark.parametrize("name", LINES)
@pytest.mark.parametrize(
    ["script", "read", "left"],
    [
        (READ + "response.headers[NAME]", ", ".join, list),
        (READ + "response.headers.get(NAME)", ", ".join, list),
        (READ + "response.headers.pop(NAME, None)", ", ".join, lambda lines: []),
        ("del response.headers[NAME]", None, lambda lines: []),
        (
            "for name in list(response.headers):\n  if name == NAME.lower(): del response.headers[name]",
            None,
            lambda lines: [],
        ),
        ("response.headers[NAME] = 'new'", None, lambda lines: ["new"]),
        ("response.headers[NAME] = response.headers[NAME] + ', new'", None, lambda lines: [", ".join([*lines, "new"])]),
        ("response.headers.add(NAME, 'new')", None, lambda lines: [*lines, "new"]),
        (READ + "'|'.join(response.headers.getall(NAME))", "|".join, list),
        (READ + "'|'.join(response.headers.popall(NAME))", "|".join, lambda lines: []),
        (READ + "'|'.join([v for k, v in response.headers.items() if k == NAME.lower()])", "|".join, list),
    ],
    ids="read get pop del strip assign append add getall popall items".split(),
)
async def test_a_proxy_level_rule_on_every_line(transport, use_cache, name, script, read, left):  # noqa: F811
    lines = LINES[name]
    fields = "".join(f"{name}: {line}\r\n" for line in lines)
    reply = f"HTTP/1.1 200 OK\r\nCache-Control: max-age=300\r\n{fields}Content-Length: 2\r\n\r\nok".encode()

    responses = await answers(
        "on_response", script.replace("NAME", repr(name)), use_cache=use_cache, reply=reply, transport=transport
    )

    if use_cache and name != "Set-Cookie":  # a response setting a cookie is never stored
        assert [headers["x-cache"] for headers in responses] == ["MISS", "HIT"]
    for headers in responses:
        assert headers.getall("x-read", None) == (read and [read(lines)])
        assert headers.getall(name, []) == left(lines)
