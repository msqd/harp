"""A client too slow to take a proxied response is cut after the send timeout, and its transaction is recorded."""

import asyncio

import httpx

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.events import EVENT_TRANSACTION_ENDED
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.constants import CLIENT_DISCONNECTED

SEND_TIMEOUT = 0.2


class Upstream:
    """Answers the start of a response, and keeps it open."""

    async def _handle(self, reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\n\r\nfirst")
        await writer.drain()
        self._writers.append(writer)

    async def __aenter__(self):
        self._writers = []
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *exc):
        self._server.close()
        for writer in self._writers:
            writer.transport.abort()
        await self._server.wait_closed()


class Recorder:
    def __init__(self):
        self.ended = asyncio.Event()
        self.transaction = None

    async def adispatch(self, event_id, event=None):
        if event_id == EVENT_TRANSACTION_ENDED:
            self.transaction = event.transaction
            self.ended.set()
        return event


async def test_a_client_that_stops_reading_is_cut_and_its_transaction_recorded():
    async with Upstream() as upstream:
        recorder = Recorder()
        controller = HttpProxyController(
            Remote.from_settings_dict({"endpoints": [{"url": upstream.url}]}),
            http_client=httpx.AsyncClient(),
            dispatcher=recorder,
            name="api",
        )
        kernel = ASGIKernel(
            resolver=DefaultControllerResolver(default_controller=controller),
            send_timeout=SEND_TIMEOUT,
            min_send_rate=0,
        )
        await ASGICommunicator(kernel).asgi_lifespan_startup()

        received = False

        async def receive():
            nonlocal received
            if received:
                await asyncio.Event().wait()  # the client stays connected
            received = True
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):  # a client that takes the headers, then never reads the body
            if message["type"] == "http.response.body":
                await asyncio.Event().wait()

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 1234),
            "server": ("127.0.0.1", 4000),
            "scheme": "http",
            "http_version": "1.1",
            "root_path": "",
        }
        await asyncio.wait_for(kernel(scope, receive, send), 5)
        await asyncio.wait_for(recorder.ended.wait(), 5)
        await controller.proxy.http_client.aclose()

    assert CLIENT_DISCONNECTED in recorder.transaction.markers
