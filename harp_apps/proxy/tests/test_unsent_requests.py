"""A request that never reaches the transport never counts against the upstream (#1843).

Through a real server (Hypercorn and the ASGI kernel) and the http client chain HARP builds.
"""

import contextlib

import httpx
import pytest
from whistle import AsyncEventDispatcher

from harp.config import ConfigurationBuilder
from harp.http import HttpRequest
from harp.utils.network import get_available_network_port
from harp_apps.http_cache.storages import AsyncStorage
from harp_apps.http_client.aiohttp_transport import AiohttpTransport
from harp_apps.http_client.events import EVENT_FILTER_HTTP_CLIENT_REQUEST
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.constants import DOWN
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.events import EVENT_FILTER_PROXY_REQUEST, EVENT_TRANSACTION_MESSAGE
from harp_apps.proxy.settings.remote import Remote
from harp_apps.proxy.tests.test_invalid_request_header import TRANSPORTS, get, get_http2, proxy, status_of
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

LIVENESS = [("naive", 1), ("leaky", 12)]


def answer(status: str, *headers: str) -> bytes:
    lines = [f"HTTP/1.1 {status}", *headers, "Content-Length: 0", "", ""]
    return "\r\n".join(lines).encode()


STORABLE = answer("200 OK", "Cache-Control: max-age=3600")
ORIGINS_OWN = answer("416 Range Not Satisfiable")

#: Values hishel cannot read.
UNREADABLE_RANGES = [b"x", b"bytes=a-b", b"bytes=0-1=2", b"bytes=5"]


@pytest.fixture(params=[True, False], ids=["cache", "no cache"])
def cache(request):
    return request.param


@pytest.mark.parametrize("value", UNREADABLE_RANGES)
@pytest.mark.parametrize("method", [b"GET", b"HEAD"])
async def test_an_unreadable_range_goes_upstream_as_received(value, method, cache):
    async with RawServer(ORIGINS_OWN) as origin, proxy(origin.url, cache=cache) as (port, remote):
        status, _ = await get(port, b"Range: " + value, method=method)

        assert status == 416
        assert b"\r\nrange: " + value + b"\r\n" in origin.requests[0].lower()
        assert status_of(remote) != DOWN


@pytest.mark.parametrize("value", UNREADABLE_RANGES)
@pytest.mark.parametrize("method", [b"GET", b"HEAD"])
async def test_an_unreadable_range_is_not_answered_from_a_stored_entry(value, method, cache):
    async with RawServer(STORABLE, ORIGINS_OWN) as origin, proxy(origin.url, cache=cache) as (port, _):
        assert (await get(port, method=method))[0] == 200

        status, _ = await get(port, b"Range: " + value, method=method)

        assert status == 416
        assert b"\r\nrange: " + value + b"\r\n" in origin.requests[-1].lower()
        assert len(origin.requests) == 2


@pytest.mark.parametrize("method", [b"GET", b"HEAD"])
async def test_the_stored_entry_of_the_test_above_is_a_hit_without_range(method):
    async with RawServer(STORABLE, ORIGINS_OWN) as origin, proxy(origin.url) as (port, _):
        for _ in range(2):
            assert (await get(port, method=method))[0] == 200

        assert len(origin.requests) == 1


async def test_a_readable_range_behaves_as_before(cache):
    async with (
        RawServer(STORABLE, answer("206 Partial Content")) as origin,
        proxy(origin.url, cache=cache) as (port, _),
    ):
        assert (await get(port))[0] == 200

        assert (await get(port, b"Range: bytes=0-1"))[0] == 206
        assert b"\r\nrange: bytes=0-1\r\n" in origin.requests[-1].lower()


def listening(event_id, listener):
    dispatcher = AsyncEventDispatcher()
    dispatcher.add_listener(event_id, listener)
    return dispatcher


def failing(event_id, error):
    async def fail(event):
        raise error

    return listening(event_id, fail)


class BrokenStorage(AsyncStorage):
    async def get_entries(self, key):
        raise RuntimeError("cache storage broke")


BEFORE_SENDING = {
    "request filter": lambda: {"dispatcher": failing(EVENT_FILTER_PROXY_REQUEST, RuntimeError("rule broke"))},
    "client filter": lambda: {"client_dispatcher": failing(EVENT_FILTER_HTTP_CLIENT_REQUEST, RuntimeError("broke"))},
    "client filter, network error": lambda: {
        "client_dispatcher": failing(EVENT_FILTER_HTTP_CLIENT_REQUEST, httpx.ConnectError("a rule's own call"))
    },
    "cache": lambda: {"storage": BrokenStorage(MemoryBlobStorage())},
}


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize("where", list(BEFORE_SENDING))
async def test_an_error_raised_before_sending_never_counts(where, liveness, requests):
    async with RawServer() as origin, proxy(origin.url, liveness=liveness, **BEFORE_SENDING[where]()) as (port, remote):
        for _ in range(requests):
            assert (await get(port))[0] >= 500

        assert origin.requests == []
        assert status_of(remote) != DOWN


@pytest.mark.parametrize("liveness, requests", LIVENESS)
async def test_a_purge_the_cache_fails_to_answer_never_counts(liveness, requests):
    storage = BrokenStorage(MemoryBlobStorage())
    async with (
        RawServer() as origin,
        proxy(origin.url, liveness=liveness, storage=storage, purge=True) as (port, remote),
    ):
        for _ in range(requests):
            assert (await get(port, method=b"PURGE"))[0] == 500

        assert origin.requests == []
        assert status_of(remote) != DOWN


class Raising(httpx.AsyncBaseTransport):
    def __init__(self, error):
        self.error = error

    async def handle_async_request(self, request):
        raise self.error


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize(
    "error",
    [httpx.ConnectTimeout("t"), httpx.ReadError("r"), httpx.RemoteProtocolError("p"), RuntimeError("bug")],
    ids=lambda error: type(error).__name__,
)
async def test_an_error_raised_by_the_transport_still_counts(error, liveness, requests, cache):
    async with proxy("http://127.0.0.1:9", bottom=Raising(error), liveness=liveness, cache=cache) as (port, remote):
        for _ in range(requests):
            await get(port)

        assert status_of(remote) == DOWN


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize("transport", list(TRANSPORTS))
async def test_a_refused_connection_still_counts(transport, liveness, requests, cache):
    url = f"http://127.0.0.1:{get_available_network_port()}"
    async with proxy(url, transport, liveness=liveness, cache=cache) as (port, remote):
        for _ in range(requests):
            await get(port)

        assert status_of(remote) == DOWN


async def replace_request(event):
    event.request = HttpRequest(method=event.request.method, path=event.request.path)


async def replace_client_request(event):
    event.request = httpx.Request(event.request.method, event.request.url, headers=event.request.headers)


async def assign_client_extensions(event):
    event.request.extensions = {}


REPLACED = {
    "request": lambda: {"dispatcher": listening(EVENT_FILTER_PROXY_REQUEST, replace_request)},
    "client request": lambda: {
        "client_dispatcher": listening(EVENT_FILTER_HTTP_CLIENT_REQUEST, replace_client_request)
    },
    "client request extensions": lambda: {
        "client_dispatcher": listening(EVENT_FILTER_HTTP_CLIENT_REQUEST, assign_client_extensions)
    },
}


@pytest.fixture(params=list(REPLACED))
def replaced(request):
    return REPLACED[request.param]()


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize("transport", list(TRANSPORTS))
async def test_a_refused_connection_counts_whatever_a_filter_replaced(replaced, transport, liveness, requests, cache):
    url = f"http://127.0.0.1:{get_available_network_port()}"
    async with proxy(url, transport, liveness=liveness, cache=cache, **replaced) as (port, remote):
        for _ in range(requests):
            assert (await get(port))[0] == 503

        assert status_of(remote) == DOWN


@pytest.mark.parametrize("liveness, requests", LIVENESS)
async def test_an_error_before_sending_never_counts_whatever_a_filter_replaced(replaced, liveness, requests, cache):
    async def fail(event):
        raise RuntimeError("a later rule broke")

    replaced.setdefault("client_dispatcher", AsyncEventDispatcher()).add_listener(
        EVENT_FILTER_HTTP_CLIENT_REQUEST, fail, priority=10
    )
    async with RawServer() as origin, proxy(origin.url, liveness=liveness, cache=cache, **replaced) as (port, remote):
        for _ in range(requests):
            assert (await get(port))[0] == 500

        assert origin.requests == []
        assert status_of(remote) != DOWN


async def test_what_is_forwarded_is_recorded_whatever_a_filter_replaced(replaced, cache):
    recorded = []

    async def record(event):
        recorded.append(event.message.kind)

    replaced.setdefault("dispatcher", AsyncEventDispatcher()).add_listener(EVENT_TRANSACTION_MESSAGE, record)
    async with RawServer() as origin, proxy(origin.url, cache=cache, **replaced) as (port, _):
        assert (await get(port))[0] == 200

    assert recorded.count("forwarded-request") == 1


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize("transport", list(TRANSPORTS))
async def test_an_endpoint_behind_a_closed_egress_proxy_goes_down(transport, liveness, requests, cache):
    egress_proxy = f"http://127.0.0.1:{get_available_network_port()}"
    async with (
        RawServer() as origin,
        proxy(origin.url, transport, liveness=liveness, cache=cache, egress_proxy=egress_proxy) as (port, remote),
    ):
        for _ in range(requests):
            assert (await get(port))[0] == 503

        assert origin.requests == []
        assert status_of(remote) == DOWN


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize("egress_proxy", [None, "http://127.0.0.1:9"], ids=["direct", "egress proxy"])
async def test_a_request_which_cannot_be_built_never_counts(egress_proxy, liveness, requests, cache):
    async def set_header(event):
        event.request.headers["x-rule"] = "\ud800"  # no encoding takes a lone surrogate

    dispatcher = listening(EVENT_FILTER_PROXY_REQUEST, set_header)
    async with (
        RawServer() as origin,
        proxy(origin.url, liveness=liveness, cache=cache, dispatcher=dispatcher, egress_proxy=egress_proxy) as (
            port,
            remote,
        ),
    ):
        for _ in range(requests):
            assert (await get(port))[0] == 500

        assert origin.requests == []
        assert status_of(remote) != DOWN


class Silent(AsyncFilterableTransport):
    """A custom ``proxy_transport`` built on HARP's, which sends on its own and tells nothing."""

    async def handle_async_request(self, request):
        return await self._transport.handle_async_request(request)


@pytest.mark.parametrize("liveness, requests", LIVENESS)
async def test_a_custom_proxy_transport_which_tells_nothing_leaves_failures_to_the_remote(liveness, requests, cache):
    bottom = Silent(AiohttpTransport(), AsyncEventDispatcher())
    url = f"http://127.0.0.1:{get_available_network_port()}"
    async with proxy(url, chain=bottom, liveness=liveness, cache=cache) as (port, remote):
        for _ in range(requests):
            await get(port)

        assert status_of(remote) == DOWN


UNENCODABLE_HOSTS = {
    "empty label": "api..example.com",
    "64 characters": f"{'a' * 64}.example.com",
    "non-ascii": "é..example.com",
}


@pytest.mark.parametrize("liveness, requests", LIVENESS)
@pytest.mark.parametrize("transport", list(TRANSPORTS))
@pytest.mark.parametrize("host", list(UNENCODABLE_HOSTS))
async def test_a_host_name_which_cannot_be_encoded_counts_like_an_unresolvable_one(
    host, transport, liveness, requests, cache
):
    url = f"http://{UNENCODABLE_HOSTS[host]}/"
    async with proxy(url, transport, liveness=liveness, cache=cache) as (port, remote):
        for _ in range(requests):
            assert (await get(port))[0] == 503

        assert status_of(remote) == DOWN


@pytest.mark.parametrize("liveness, requests", LIVENESS)
async def test_a_5xx_still_counts_when_configured(liveness, requests, cache):
    async with (
        RawServer(answer("503 Service Unavailable")) as origin,
        proxy(origin.url, liveness=liveness, cache=cache, break_on=["http_5xx"]) as (port, remote),
    ):
        for _ in range(requests):
            await get(port)

        assert status_of(remote) == DOWN


async def test_a_failed_revalidation_still_counts():
    stale = answer("200 OK", "Cache-Control: max-age=0", 'ETag: "v1"')
    async with RawServer(stale, b"garbage\r\n\r\n") as origin, proxy(origin.url) as (port, remote):
        assert (await get(port))[0] == 200

        await get(port)

        assert b"if-none-match" in origin.requests[-1].lower()
        assert status_of(remote) == DOWN


class UnreadableBody(AsyncStorage):
    """Stores as usual, and fails while the body of a stored entry is read."""

    async def get_entries(self, key):
        async def broken():
            raise RuntimeError("cache storage broke")
            yield

        entries = await super().get_entries(key)
        for entry in entries:
            entry.response.stream = broken()
        return entries


async def test_a_stored_body_failing_to_be_read_never_counts():
    async with (
        RawServer(answer("200 OK", "Cache-Control: max-age=3600")) as origin,
        proxy(origin.url, storage=UnreadableBody(MemoryBlobStorage())) as (port, remote),
    ):
        await get(port)

        # the status and headers are gone when the body breaks: the client sees its connection cut
        with contextlib.suppress(ConnectionError):
            await get(port)

        assert len(origin.requests) == 1
        assert status_of(remote) != DOWN


@pytest.mark.parametrize("transport", list(TRANSPORTS))
async def test_a_path_too_long_once_encoded_is_answered_414(transport, cache):
    path = b"/" + b'"' * 22000
    async with RawServer() as origin, proxy(origin.url, transport, cache=cache) as (port, remote):
        status, _ = await get_http2(port, path=path)

        assert status == 414
        assert origin.requests == []
        assert status_of(remote) != DOWN


async def test_a_path_under_the_limit_once_encoded_is_forwarded(cache):
    async with RawServer() as origin, proxy(origin.url, cache=cache) as (port, _):
        status, _ = await get_http2(port, path=b"/" + b'"' * 21000)

        assert status == 200
        assert origin.requests[0].startswith(b"GET /" + b"%22" * 21000 + b" ")


async def test_a_path_of_few_characters_too_long_once_encoded_is_answered_414():
    # each of these is six bytes once encoded; no server here lets them through unencoded
    controller = HttpProxyController(
        Remote.from_settings_dict({"endpoints": [{"url": "http://127.0.0.1:9/"}]}),
        http_client=httpx.AsyncClient(),
        name="api",
    )

    response = await controller(HttpRequest(path="/" + "é" * 11000))

    assert response.status == 414


async def test_a_client_which_does_not_tell_when_it_forwards_leaves_every_failure_to_the_remote():
    # a custom ``proxy_transport``: no way to know whether anything was sent, errors count as before
    url = f"http://127.0.0.1:{get_available_network_port()}/"
    remote = Remote.from_settings_dict({"endpoints": [{"url": url}], "liveness": {"type": "naive"}})
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient(), name="api")

    await controller(HttpRequest())

    assert status_of(remote) == DOWN


@pytest.mark.parametrize("applications", [["http_client"], ["http_client", "http_cache"]], ids=["no cache", "cache"])
async def test_the_client_harp_builds_tells_when_it_forwards(applications):
    system = await ConfigurationBuilder({"applications": applications}, use_default_applications=False).abuild_system(
        validate_dependencies=False
    )
    url = f"http://127.0.0.1:{get_available_network_port()}/"
    remote = Remote.from_settings_dict({"endpoints": [{"url": url}], "liveness": {"type": "naive"}})
    controller = HttpProxyController(remote, http_client=system.provider.get(httpx.AsyncClient), name="api")

    async def fail(event):
        raise RuntimeError("a rule broke")

    system.dispatcher.add_listener(EVENT_FILTER_HTTP_CLIENT_REQUEST, fail)
    response = await controller(HttpRequest())
    await system.dispose()

    assert response.status == 500
    assert status_of(remote) != DOWN


async def test_a_range_the_cache_reads_and_ignores_is_still_answered_from_it():
    async with RawServer(STORABLE, ORIGINS_OWN) as origin, proxy(origin.url) as (port, _):
        assert (await get(port))[0] == 200

        assert (await get(port, b"Range: bytes=0-1,2-3"))[0] == 200
        assert len(origin.requests) == 1
