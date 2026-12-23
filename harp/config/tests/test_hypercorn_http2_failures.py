"""A request the server cannot handle costs an HTTP/2 connection nothing but that request, and a connection whose tasks
are cancelled, whatever the reason, is released."""

import asyncio
import socket
import struct
from types import SimpleNamespace

import h2.config
import h2.connection
import h2.events
import h2.settings
import pytest
from hypercorn.config import Config
from hypercorn.events import Closed, RawData
from hypercorn.protocol.h2 import H2Protocol

from harp.asgi.kernel import ASGIKernel
from harp.config.adapters.hypercorn import HypercornAdapter
from harp.controllers import DefaultControllerResolver
from harp.http import HttpRequest, HttpResponse
from harp.utils.network import Bind, get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator

#: Far below the time a client is given to take what the server holds for it (a minute), which would release it too.
SOON = 3
LARGE = 8 * 1024 * 1024
NON_ASCII = "é".encode()
#: A ping the server fails on, see :func:`failing_ping`.
FAILING_PING = b"failing!"


def connection_tasks() -> set[asyncio.Task]:
    """The live connections of the server: hypercorn runs each in a task, done once its socket is closed."""
    return {task for task in asyncio.all_tasks() if task.get_coro().__qualname__.endswith("_server_callback")}


class Server:
    def __init__(self):
        self.port = get_available_network_port()
        self.shutdown = asyncio.Event()
        self.reached = asyncio.Event()
        self.answer = asyncio.Event()

    async def controller(self, request: HttpRequest):
        if request.path == "/pending":
            self.reached.set()
            await self.answer.wait()
        if request.path == "/large":
            return HttpResponse(b"x" * LARGE)
        return HttpResponse(request.path.encode())

    async def start(self):
        kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=self.controller))
        await ASGICommunicator(kernel).asgi_lifespan_startup()
        system = SimpleNamespace(binds=[Bind("127.0.0.1", self.port)], asgi_app=kernel, config={})
        self.running = asyncio.ensure_future(HypercornAdapter(system).serve(shutdown_trigger=self.shutdown.wait))
        await asyncio.to_thread(wait_for_port, self.port, "127.0.0.1")

    async def stop(self):
        self.shutdown.set()
        done, _ = await asyncio.wait({self.running}, timeout=SOON)
        return bool(done)

    async def released(self) -> bool:
        """Whether every connection ends soon."""
        tasks = connection_tasks()
        return not tasks or not (await asyncio.wait(tasks, timeout=SOON))[1]


@pytest.fixture
async def server(monkeypatch):
    monkeypatch.setattr(Config, "keep_alive_timeout", 0.2)
    server = Server()
    await server.start()
    try:
        yield server
    finally:
        server.answer.set()
        if not await server.stop():
            # cancelled again, whatever is still blocked lets go
            for task in asyncio.all_tasks() - {asyncio.current_task()}:
                if "hypercorn" in task.get_coro().cr_code.co_filename:
                    task.cancel()
            await asyncio.wait({server.running}, timeout=SOON)


@pytest.fixture
def failing_ping(monkeypatch):
    """Stands for any failure hypercorn does not catch: it cancels every task of the connection."""
    handle = H2Protocol.handle

    async def failing_handle(self, event):
        if isinstance(event, RawData) and FAILING_PING in event.data:
            raise RuntimeError("failing ping")
        await handle(self, event)

    monkeypatch.setattr(H2Protocol, "handle", failing_handle)


def headers(path: bytes = b"/", method: bytes = b"GET"):
    return [(b":method", method), (b":path", path), (b":scheme", b"http"), (b":authority", b"localhost")]


def websocket(path: bytes = b"/", *extra):
    return [*headers(path, b"CONNECT"), (b":protocol", b"websocket"), (b"sec-websocket-version", b"13"), *extra]


class Client:
    """An HTTP/2 client that sends what it is told to, valid or not."""

    @classmethod
    async def connect(cls, port: int, *, window: int = 65535, receive_buffer: int | None = None):
        self = cls()
        sock = socket.socket()
        if receive_buffer:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, receive_buffer)
        sock.connect(("127.0.0.1", port))
        sock.setblocking(False)
        self.reader, self.writer = await asyncio.open_connection(sock=sock)
        self.connection = h2.connection.H2Connection(
            h2.config.H2Configuration(
                client_side=True,
                header_encoding=None,
                validate_outbound_headers=False,
                normalize_outbound_headers=False,
            )
        )
        self.connection.local_settings = h2.settings.Settings(
            client=True, initial_values={h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: window}
        )
        self.connection.initiate_connection()
        if window > 65535:
            self.connection.increment_flow_control_window(window - 65535)
        self.events = []
        return self

    async def request(self, stream_id: int, request_headers, *, end_stream=True):
        self.connection.send_headers(stream_id, request_headers, end_stream=end_stream)
        await self.flush()

    async def flush(self):
        self.writer.write(self.connection.data_to_send())
        await self.writer.drain()

    async def until(self, found):
        """Reads until an event satisfies ``found``, and returns it: none if the server hangs up or stays silent."""
        try:
            async with asyncio.timeout(SOON):
                while (event := next(filter(found, self.events), None)) is None:
                    if not (data := await self.reader.read(65536)):
                        return None
                    self.events += self.connection.receive_data(data)
                    await self.flush()
                return event
        except (TimeoutError, ConnectionError):
            return None

    async def status(self, stream_id: int) -> int | None:
        """The status of the response, once it is complete."""

        def ended(event):
            return isinstance(event, h2.events.StreamEnded) and event.stream_id == stream_id

        if await self.until(ended) is None:
            return None
        (response,) = (
            event
            for event in self.events
            if isinstance(event, h2.events.ResponseReceived) and event.stream_id == stream_id
        )
        return int(dict(response.headers)[b":status"])

    def leave(self):
        self.writer.close()


async def _pending(server) -> Client:
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/pending"))
    await server.reached.wait()
    return client


@pytest.mark.parametrize(
    "malformed",
    [
        pytest.param(headers(b"/" + NON_ASCII), id="path"),
        pytest.param(headers(method=NON_ASCII), id="method"),
        pytest.param([(b":method", b"CONNECT"), (b":authority", b"localhost")], id="connect"),
        pytest.param(websocket(b"/" + NON_ASCII), id="websocket-path"),
        pytest.param(websocket(b"/", (b"sec-websocket-protocol", NON_ASCII)), id="websocket-header"),
    ],
)
async def test_a_malformed_request_is_refused_and_costs_only_itself(server, malformed):
    client = await _pending(server)

    await client.request(3, malformed, end_stream=False)
    assert await client.status(3) == 400
    client.connection.send_data(3, b"the rest of the request", end_stream=True)

    await client.request(5, headers())
    assert await client.status(5) == 200
    server.answer.set()
    assert await client.status(1) == 200

    client.leave()
    assert await server.released()


async def test_a_connection_keeps_nothing_of_the_malformed_requests(server):
    client = await Client.connect(server.port)
    # more than the thousand streams hypercorn keeps the priority of, as many at a time as HARP lets a client open
    for first in range(1, 2 * 1056, 2 * 32):
        for stream_id in range(first, first + 2 * 32, 2):
            client.connection.send_headers(stream_id, headers(b"/" + NON_ASCII), end_stream=True)
        await client.flush()
        assert await client.status(stream_id) == 400

    await client.request(stream_id + 2, headers())
    assert await client.status(stream_id + 2) == 200


async def test_a_connection_sending_only_malformed_requests_is_closed_once_idle(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/" + NON_ASCII))
    assert await client.status(1) == 400

    assert await server.released()


@pytest.mark.parametrize("path", [b"/%C3%A9", b"/?q=" + NON_ASCII], ids=["percent-encoded-path", "raw-query"])
async def test_encoded_paths_and_raw_queries_are_served(server, path):
    client = await Client.connect(server.port)
    await client.request(1, headers(path))

    assert await client.status(1) == 200
    client.leave()


async def test_a_body_sent_after_its_response_costs_nothing(server):
    client = await _pending(server)
    await client.request(3, headers(method=b"POST"), end_stream=False)
    assert await client.status(3) == 200

    for _ in range(3):
        client.connection.send_data(3, b"x" * 16384)
    await client.flush()

    # what the discarded body took of the connection's window is given back
    assert await client.until(lambda e: isinstance(e, h2.events.WindowUpdated) and e.stream_id == 0)
    await client.request(5, headers())
    assert await client.status(5) == 200
    server.answer.set()
    assert await client.status(1) == 200


async def test_more_priorities_than_the_server_keeps_leave_the_pending_requests_alone(server):
    client = await _pending(server)

    for stream_id in range(1001, 3003, 2):
        client.connection.prioritize(stream_id)
    await client.flush()
    client.connection.ping(b"12345678")
    await client.flush()
    assert await client.until(lambda e: isinstance(e, h2.events.PingAckReceived))

    server.answer.set()
    assert await client.status(1) == 200
    client.leave()
    assert await server.released()


async def _pending_behind_a_full_window(server) -> Client:
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/large"))
    assert await client.until(lambda e: isinstance(e, h2.events.DataReceived))
    await client.request(3, headers(b"/pending"))
    await server.reached.wait()
    return client


async def _pending_behind_a_client_that_does_not_read(server) -> Client:
    client = await Client.connect(server.port, window=2 * LARGE, receive_buffer=4096)
    await client.request(3, headers(b"/pending"))
    await server.reached.wait()
    await client.request(5, headers(b"/large"))
    # The response fills the kernel buffers, then the server's own.
    async with asyncio.timeout(SOON):
        while not any(
            task.get_coro().cr_frame.f_locals["writer"].transport.get_write_buffer_size() for task in connection_tasks()
        ):
            await asyncio.sleep(0.01)
    return client


states = pytest.mark.parametrize(
    "connect", [_pending, _pending_behind_a_full_window, _pending_behind_a_client_that_does_not_read]
)


@states
async def test_a_connection_that_fails_is_released(failing_ping, server, connect):
    client = await connect(server)
    client.connection.ping(FAILING_PING)
    client.writer.write(client.connection.data_to_send())

    assert await server.released()


@states
async def test_a_connection_whose_client_leaves_is_released(server, connect):
    client = await connect(server)
    server.answer.set()
    client.writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    client.writer.transport.abort()

    assert await server.released()


@states
async def test_the_server_stops_after_a_connection_failed(failing_ping, server, connect):
    client = await connect(server)
    client.connection.ping(FAILING_PING)
    client.writer.write(client.connection.data_to_send())

    assert await server.stop()


async def test_a_request_read_once_the_connection_is_closed_is_not_served(monkeypatch, server):
    handle = H2Protocol.handle

    async def close_first(self, event):
        if isinstance(event, RawData) and FAILING_PING in event.data:
            await handle(self, Closed())  # as when writing to the client fails
        await handle(self, event)

    monkeypatch.setattr(H2Protocol, "handle", close_first)
    client = await Client.connect(server.port)
    client.connection.ping(FAILING_PING)
    await client.request(1, headers(b"/pending"))
    client.leave()

    assert await server.released()
    assert not server.reached.is_set()


async def test_the_server_stops_after_a_malformed_request(server):
    client = await _pending(server)
    await client.request(3, headers(b"/" + NON_ASCII))
    assert await client.status(3) == 400
    server.answer.set()

    assert await server.stop()
