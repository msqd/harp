import httpx
import pytest
from whistle import AsyncEventDispatcher

from harp_apps.http_client.events import EVENT_FILTER_HTTP_CLIENT_REQUEST, EVENT_FILTER_HTTP_CLIENT_RESPONSE
from harp_apps.http_client.extensions import ON_FORWARD_EXTENSION
from harp_apps.http_client.transports import AsyncFilterableTransport


class ClosableStream(httpx.AsyncByteStream):
    closed = False

    async def __aiter__(self):
        yield b"upstream"

    async def aclose(self):
        self.closed = True


async def test_a_replaced_upstream_response_is_closed():
    upstream = ClosableStream()
    dispatcher = AsyncEventDispatcher()

    async def replace(event):
        event.set_response(httpx.Response(503, content=b"replaced"))

    dispatcher.add_listener(EVENT_FILTER_HTTP_CLIENT_RESPONSE, replace)
    transport = AsyncFilterableTransport(
        httpx.MockTransport(lambda request: httpx.Response(200, stream=upstream)), dispatcher
    )

    response = await transport.handle_async_request(httpx.Request("GET", "http://upstream.local/"))

    assert response.status_code == 503
    assert upstream.closed


@pytest.mark.parametrize(
    "headers",
    [
        [("Expect", "100-continue")],
        [("eXPECT", "100-Continue")],
        [("Expect", "100-continue"), ("expect", "100-continue")],
        [("Expect", "something-else")],
        [],
    ],
    ids=["usual", "other-case", "several-lines", "other-value", "set-by-a-filter"],
)
async def test_expect_is_never_sent_nor_reported_as_sent(headers):
    dispatcher, sent, reported = AsyncEventDispatcher(), [], []

    async def filter_request(event):
        if not headers:
            event.request.headers["Expect"] = "100-continue"

    async def on_forward(request):
        reported.append(request.headers.raw)

    def upstream(request):
        sent.append(request.headers.raw)
        return httpx.Response(200)

    dispatcher.add_listener(EVENT_FILTER_HTTP_CLIENT_REQUEST, filter_request)
    transport = AsyncFilterableTransport(httpx.MockTransport(upstream), dispatcher)

    await transport.handle_async_request(
        httpx.Request(
            "GET",
            "http://upstream.local/",
            headers=[("Host", "x"), *headers, ("X-Kept", "1")],
            extensions={ON_FORWARD_EXTENSION: on_forward},
        )
    )

    assert sent == reported == [[(b"Host", b"x"), (b"X-Kept", b"1")]]
