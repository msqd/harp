"""
The query string an origin receives (#1886), read off the request line of a raw server on a socket, on every upstream
transport.

A query no rule wrote to is forwarded as received. Most tests send their bytes to a real HARP server; the ones an HTTP/1
server would refuse before HARP sees them hand the query to the controller as an ASGI scope.
"""

import asyncio
import os
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest
from hishel import SpecificationPolicy
from hypercorn.asyncio import serve
from hypercorn.config import Config
from multidict import MultiDict
from whistle import AsyncEventDispatcher

import harp
from harp.asgi import ASGIKernel
from harp.asgi.bridge.requests import HttpRequestAsgiBridge
from harp.controllers import DefaultControllerResolver
from harp.http import HttpRequest, get_serializer_for
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_cache.transports import AsyncCacheTransport
from harp_apps.http_client.events import EVENT_FILTER_HTTP_CLIENT_REQUEST
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.controllers import MAX_FORWARDED_URL_LENGTH, HttpProxyController
from harp_apps.proxy.events import EVENT_FILTER_PROXY_REQUEST, EVENT_TRANSACTION_MESSAGE
from harp_apps.proxy.settings.remote import Remote
from harp_apps.rules.settings import RulesSettings
from harp_apps.rules.subscribers import RulesSubscriber
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

CACHEABLE = b"HTTP/1.1 200 OK\r\nCache-Control: max-age=300\r\nContent-Length: 2\r\n\r\nok"


@pytest.fixture(params=TRANSPORT_TYPES)
async def transport(request):
    transport = transport_class(request.param)()
    yield transport
    await transport.aclose()


def controller_for(url, transport, *, dispatcher=None) -> HttpProxyController:
    remote = Remote.from_settings_dict({"endpoints": [{"url": url}]})
    client = httpx.AsyncClient(transport=transport, timeout=5.0)
    return HttpProxyController(remote, http_client=client, dispatcher=dispatcher, name="api", logging=False)


def dispatcher_with(*, rule=None, messages=None) -> AsyncEventDispatcher:
    dispatcher = AsyncEventDispatcher()
    if rule:

        async def on_request(event):
            rule(event.request)

        dispatcher.add_listener(EVENT_FILTER_PROXY_REQUEST, on_request)
    if messages is not None:

        async def on_message(event):
            messages.append(get_serializer_for(event.message).summary)

        dispatcher.add_listener(EVENT_TRANSACTION_MESSAGE, on_message)
    return dispatcher


@asynccontextmanager
async def harp_server(controller):
    """The controller behind the ASGI kernel and a real server; yields a client sending the request target as given."""
    shutdown, port = asyncio.Event(), get_available_network_port()
    kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    config = Config()
    config.bind = [f"127.0.0.1:{port}"]
    server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")

    async def get(target: bytes) -> bytes:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET " + target + b" HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), timeout=10)
        writer.close()
        return answer.split(b"\r\n", 1)[0]

    try:
        yield get
    finally:
        shutdown.set()
        await server


def asgi_request(query_string: bytes, path: str = "/q") -> HttpRequest:
    scope = {"type": "http", "method": "GET", "path": path, "query_string": query_string, "headers": []}
    receive = AsyncMock(return_value={"type": "http.request", "body": b"", "more_body": False})
    return HttpRequest(HttpRequestAsgiBridge(scope, receive))


async def send(controller, request: HttpRequest):
    response = await controller(request)
    async for _ in response.stream:
        pass
    return response


def request_lines(origin: RawServer) -> list[bytes]:
    return [raw.split(b"\r\n", 1)[0] for raw in origin.requests]


@pytest.mark.parametrize(
    "target",
    [
        b"/q?a=x,y",
        b"/q?flag",
        b"/q?a=%2e",
        b"/q?a=a%2eb",
        b"/q?a=%c3%a9",
        b"/q?a=%ff",
        b"/q?a=%c3%28",
        b"/q?a=1+2%202",
        b"/q?a=2&b=1&a=1",
        b"/q?a=x,y&flag&b=%ff&c=a%2eb",
        b"/q?&&a==&=b&%&%zz",
        b"/q?a=!$'()*,-./:;?@[\\]^_`{|}~",
        b"/q??a=1?",
    ],
)
async def test_an_untouched_query_reaches_the_origin_as_received(transport, target):
    async with RawServer() as origin, harp_server(controller_for(origin.url, transport)) as get:
        assert await get(target) == b"HTTP/1.1 200 "

    assert request_lines(origin) == [b"GET " + target + b" HTTP/1.1"]


async def test_a_bare_question_mark_is_not_part_of_what_the_asgi_server_hands_over(transport):
    async with RawServer() as origin, harp_server(controller_for(origin.url, transport)) as get:
        await get(b"/q?")

    assert request_lines(origin) == [b"GET /q HTTP/1.1"]


def _add(request):
    request.query.add("c", "3,4")


def _remove(request):
    del request.query["b"]


def _replace_a_value(request):
    request.query["a"] = "z w"


def _replace_the_query(request):
    request.query = MultiDict([("n", "x,y")])


def _replace_with_a_dict(request):
    request.query = {"n": 1}


def _clear(request):
    request.query.clear()


def _replace_with_an_empty_dict(request):
    request.query = {}


def _unset(request):
    request.query = None


@pytest.mark.parametrize(
    ["rule", "forwarded"],
    [
        (_add, b"/q?a=x%2Cy&b=&c=3%2C4"),
        (_remove, b"/q?a=x%2Cy"),
        (_replace_a_value, b"/q?a=z+w&b="),
        (_replace_the_query, b"/q?n=x%2Cy"),
        (_replace_with_a_dict, b"/q?n=1"),
        (_clear, b"/q"),
        (_replace_with_an_empty_dict, b"/q"),
        (_unset, b"/q"),
    ],
)
async def test_a_query_a_rule_changed_is_forwarded_encoded_with_the_change(transport, rule, forwarded):
    async with RawServer() as origin:
        controller = controller_for(origin.url, transport, dispatcher=dispatcher_with(rule=rule))
        async with harp_server(controller) as get:
            await get(b"/q?a=x,y&b")

    assert request_lines(origin) == [b"GET " + forwarded + b" HTTP/1.1"]


def _assign_a_copy(request):
    request.query = request.query.copy()


def _assign_itself(request):
    request.query = request.query


def _set_an_equal_value(request):
    request.query["role"] = "user"


def _update_with_an_equal_value(request):
    request.query.update(role="user")


@pytest.mark.parametrize("rule", [_assign_a_copy, _assign_itself, _set_an_equal_value, _update_with_an_equal_value])
async def test_a_query_a_rule_wrote_to_is_encoded_even_when_nothing_changed(transport, rule):
    async with RawServer() as origin:
        controller = controller_for(origin.url, transport, dispatcher=dispatcher_with(rule=rule))
        async with harp_server(controller) as get:
            await get(b"/q?role=user&x=1;role=admin")

    assert request_lines(origin) == [b"GET /q?role=user&x=1%3Brole%3Dadmin HTTP/1.1"]


def _only_read(request):
    query = request.query
    query.get("a"), query.getall("a"), "a" in query, list(query.items()), query.copy()
    query.pop("missing", None)
    query.popall("missing", None)
    query.setdefault("a", "z")


async def test_a_query_a_rule_only_read_is_forwarded_as_received(transport):
    async with RawServer() as origin:
        controller = controller_for(origin.url, transport, dispatcher=dispatcher_with(rule=_only_read))
        async with harp_server(controller) as get:
            await get(b"/q?a=x,y&flag")

    assert request_lines(origin) == [b"GET /q?a=x,y&flag HTTP/1.1"]


@pytest.mark.parametrize(
    "pairs",
    [
        [("a", "x,y"), ("a", "2")],
        (("a", "x,y"), ("a", "2")),
    ],
)
async def test_a_list_of_pairs_a_rule_assigned_is_forwarded(transport, pairs):
    def rule(request):
        request.query = pairs

    messages = []
    async with RawServer() as origin:
        dispatcher = dispatcher_with(rule=rule, messages=messages)
        recording = AsyncFilterableTransport(transport, dispatcher)
        async with harp_server(controller_for(origin.url, recording, dispatcher=dispatcher)) as get:
            assert await get(b"/q?b=1") == b"HTTP/1.1 200 "

    assert request_lines(origin) == [b"GET /q?a=x%2Cy&a=2 HTTP/1.1"]
    assert messages[1] == "GET /q?a=x%2Cy&a=2 HTTP/1.1"


@pytest.mark.parametrize(
    ["target", "forwarded"],
    [
        (b"/q?a=1;admin=1", b"/q?a=1%3Badmin%3D1"),
        (b"/q?a=1%3Badmin=1", b"/q?a=1%3Badmin%3D1"),
        (b"/q?a=%ff;admin=1", b"/q?a=%EF%BF%BD%3Badmin%3D1"),
    ],
)
async def test_the_documented_deny_rule_leaves_the_upstream_no_parameter_it_did_not_see(transport, target, forwarded):
    async with RawServer() as origin, harp_server(controller_for_the_deny_recipe(origin.url, transport)) as get:
        assert await get(target) == b"HTTP/1.1 200 "

    assert request_lines(origin) == [b"GET " + forwarded + b" HTTP/1.1"]


@pytest.mark.parametrize("target", [b"/q?admin=1", b"/q?a=1&%61dmin=1", b"/q?admin"])
async def test_the_documented_deny_rule_denies_the_parameter(transport, target):
    async with RawServer() as origin, harp_server(controller_for_the_deny_recipe(origin.url, transport)) as get:
        assert await get(target) == b"HTTP/1.1 403 "

    assert origin.requests == []


def _strip_with_pop(request):
    request.query = request.query.copy()
    request.query.pop("admin", None)


def _strip_with_popall(request):
    request.query = request.query.copy()
    request.query.popall("admin", None)


def _strip_with_del(request):
    request.query = request.query.copy()
    if "admin" in request.query:
        del request.query["admin"]


def _default_with_setdefault(request):
    request.query = request.query.copy()
    request.query.setdefault("role", "user")


@pytest.mark.parametrize(
    ["rule", "target", "forwarded"],
    [
        (_strip_with_pop, b"/q?a=1;admin=1", b"/q?a=1%3Badmin%3D1"),
        (_strip_with_popall, b"/q?a=1;admin=1", b"/q?a=1%3Badmin%3D1"),
        (_strip_with_del, b"/q?a=1;admin=1", b"/q?a=1%3Badmin%3D1"),
        (_default_with_setdefault, b"/q?role=user&x=1;role=admin", b"/q?role=user&x=1%3Brole%3Dadmin"),
    ],
)
async def test_the_documented_first_line_makes_a_rule_that_strips_or_defaults_hold(transport, rule, target, forwarded):
    async with RawServer() as origin:
        controller = controller_for(origin.url, transport, dispatcher=dispatcher_with(rule=rule))
        async with harp_server(controller) as get:
            assert await get(target) == b"HTTP/1.1 200 "

    assert request_lines(origin) == [b"GET " + forwarded + b" HTTP/1.1"]


def controller_for_the_deny_recipe(url, transport) -> HttpProxyController:
    settings = RulesSettings()
    settings.load(os.path.join(harp.ROOT_DIR, "docs/apps/rules/examples/deny-query.toml"))
    dispatcher = AsyncEventDispatcher()
    RulesSubscriber(settings.ruleset).subscribe(dispatcher)
    return controller_for(url, transport, dispatcher=dispatcher)


async def test_remote_rules_match_the_query_as_the_client_spelled_it(transport):
    fingerprints = []

    async def on_remote_request(event):
        fingerprints.append(event.fingerprint)

    dispatcher = AsyncEventDispatcher()
    dispatcher.add_listener(EVENT_FILTER_HTTP_CLIENT_REQUEST, on_remote_request)
    async with RawServer() as origin:
        filtered = AsyncFilterableTransport(transport, dispatcher)
        async with harp_server(controller_for(origin.url, filtered)) as get:
            await get(b"/q?a=x,y&flag")

    assert fingerprints == ["GET /q?a=x,y&flag"]


async def test_rules_and_the_record_read_a_decoded_query(transport):
    seen, messages = [], []

    def rule(request):
        seen.extend(request.query.items())

    async with RawServer() as origin:
        dispatcher = dispatcher_with(rule=rule, messages=messages)
        recording = AsyncFilterableTransport(transport, dispatcher)  # tells the controller what it forwards
        async with harp_server(controller_for(origin.url, recording, dispatcher=dispatcher)) as get:
            await get(b"/q?a=x%2cy&b=%ff&flag")

    assert seen == [("a", "x,y"), ("b", "\ufffd"), ("flag", "")]
    recorded = "GET /q?a=x%2Cy&b=%EF%BF%BD&flag= HTTP/1.1"
    assert messages[:2] == [recorded, recorded]  # the request received, then the one forwarded


async def test_a_request_built_without_an_asgi_scope_is_encoded(transport):
    async with RawServer() as origin:
        await send(controller_for(origin.url, transport), HttpRequest(path="/q", query="a=x,y&flag"))

    assert request_lines(origin) == [b"GET /q?a=x%2Cy&flag= HTTP/1.1"]


@pytest.mark.parametrize(
    ["query_string", "forwarded"],
    [
        (b"a=x,y z", b"a=x,y%20z"),
        (b"a=1 HTTP/1.1\r\nHost: evil.example\r\n\r\n", b"a=1%20HTTP/1.1%0D%0AHost:%20evil.example%0D%0A%0D%0A"),
        (b"a=\x00\t\x0b\x1f\x7f", b"a=%00%09%0B%1F%7F"),
        (b"a=1#b=2", b"a=1%23b=2"),
        (b"#@evil.example/admin", b"%23@evil.example/admin"),
        (b"a=caf\xc3\xa9", b"a=caf%C3%A9"),
        (b'a="<x>"', b"a=%22%3Cx%3E%22"),
        (b"@evil.example/../../admin", b"@evil.example/../../admin"),
    ],
)
async def test_a_query_cannot_break_out_of_the_request_line(transport, query_string, forwarded):
    async with RawServer() as origin:
        await send(controller_for(origin.url + "/base/", transport), asgi_request(query_string))

    assert request_lines(origin) == [b"GET /base/q?" + forwarded + b" HTTP/1.1"]
    host = origin.url.removeprefix("http://").encode()
    headers = [line.lower() for line in origin.requests[0].split(b"\r\n")]
    assert [line for line in headers if line.startswith(b"host:")] == [b"host: " + host]


async def test_the_query_of_the_endpoint_url_is_still_left_out(transport):
    async with RawServer() as origin:
        controller = controller_for(origin.url + "/base/?key=1", transport)
        async with harp_server(controller) as get:
            await get(b"/q?a=x,y")

    assert request_lines(origin) == [b"GET /base/q?a=x,y HTTP/1.1"]


@pytest.mark.parametrize("char", [b"a", b'"'], ids=["as-received", "once-encoded"])
async def test_a_forwarded_url_overlong_with_its_query_is_refused(transport, char):
    async with RawServer() as origin:
        length = MAX_FORWARDED_URL_LENGTH if char == b"a" else MAX_FORWARDED_URL_LENGTH // 2
        response = await send(controller_for(origin.url, transport), asgi_request(char * length))

    assert response.status == 414
    assert origin.requests == []


@pytest.mark.parametrize(
    ["first", "second", "upstream_calls"],
    [
        (b"a=x,y", b"a=x%2Cy", 2),
        (b"a=%ff", b"a=%fe", 2),
        (b"a=x,y", b"a=x,y", 1),
    ],
)
async def test_the_cache_keeps_two_spellings_of_a_query_apart(transport, first, second, upstream_calls):
    cache = AsyncCacheTransport(
        next_transport=transport, storage=AsyncStorage(MemoryBlobStorage()), policy=SpecificationPolicy()
    )
    async with RawServer(CACHEABLE) as origin, harp_server(controller_for(origin.url, cache)) as get:
        await get(b"/q?" + first)
        await get(b"/q?" + second)

    assert len(origin.requests) == upstream_calls
