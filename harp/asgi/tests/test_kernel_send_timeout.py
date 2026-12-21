"""A client that stops reading a response is cut after the send timeout, over HTTP/1.1 and HTTP/2, through the server
HARP runs: the response stream is closed and the server ends the stream. A client that reads gets the whole body."""

import asyncio
import socket
from types import SimpleNamespace

import h2.config
import h2.connection
import h2.events
import h2.settings
import pytest
from httpx import AsyncByteStream

from harp.asgi.kernel import ASGIKernel
from harp.config.adapters.hypercorn import HypercornAdapter
from harp.controllers import DefaultControllerResolver
from harp.http import HttpRequest, HttpResponse, UpstreamDisconnected
from harp.utils.network import Bind, get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator

SEND_TIMEOUT = 0.5
MIN_SEND_RATE = 1024 * 1024
CHUNK = b"x" * 65536
FINITE_CHUNKS = 16


class ChunksStream(AsyncByteStream):
    def __init__(self, count=None, *, broken=False):
        self.count = count
        self.broken = broken
        self.produced = 0
        self.closed = asyncio.Event()

    async def __aiter__(self):
        while self.count is None or self.produced < self.count:
            self.produced += 1
            yield CHUNK
        if self.broken:
            raise UpstreamDisconnected("the upstream went away")

    async def aclose(self):
        self.closed.set()


@pytest.fixture
async def server():
    streams = []

    async def controller(request: HttpRequest):
        response = HttpResponse(b"")
        if request.path == "/broken":
            response.stream = ChunksStream(1, broken=True)
        else:
            response.stream = ChunksStream(FINITE_CHUNKS if request.path == "/finite" else None)
        streams.append(response.stream)
        return response

    kernel = ASGIKernel(
        resolver=DefaultControllerResolver(default_controller=controller),
        send_timeout=SEND_TIMEOUT,
        min_send_rate=MIN_SEND_RATE,
    )
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    shutdown = asyncio.Event()
    port = get_available_network_port()
    system = SimpleNamespace(binds=[Bind("127.0.0.1", port)], asgi_app=kernel, config={})
    running = asyncio.ensure_future(HypercornAdapter(system).serve(shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
    try:
        yield port, streams
    finally:
        shutdown.set()
        await asyncio.wait_for(running, 10)


async def _cut_after(streams) -> float:
    """Seconds until the response stream is closed. What the server held meanwhile stays small: it waited for the
    client instead of buffering the body."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    while not streams:
        await asyncio.sleep(0.01)
    await asyncio.wait_for(streams[0].closed.wait(), 10)
    assert streams[0].produced * len(CHUNK) < 4 * 1024 * 1024
    return loop.time() - start


async def _h2_client(port: int, *, window: int):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
    connection.local_settings = h2.settings.Settings(
        client=True, initial_values={h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: window}
    )
    connection.initiate_connection()
    return reader, writer, connection


def _get(connection, path: bytes):
    connection.send_headers(
        1, [(b":method", b"GET"), (b":path", path), (b":scheme", b"http"), (b":authority", b"x")], end_stream=True
    )


async def test_an_http1_client_that_never_reads_is_cut(server):
    port, streams = server
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.connect(("127.0.0.1", port))
    reader, writer = await asyncio.open_connection(sock=sock)
    reader._transport.pause_reading()  # the client reads nothing more: the server's buffers fill up
    writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    await writer.drain()
    try:
        assert SEND_TIMEOUT <= await _cut_after(streams) < 5
        reader._transport.resume_reading()
        await asyncio.wait_for(reader.read(), 5)  # what was sent before the cut, then the server hangs up
    finally:
        writer.close()


async def test_an_http1_client_that_never_reads_is_given_the_kernel_allowance_over_default_buffers(server):
    # default kernel buffers on both ends: the kernel holds megabytes ahead of the server, and a reader at the minimum
    # rate is given the time 1 MiB of it takes on top of the server's own buffers, so the cut comes no sooner
    port, streams = server
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    reader._transport.pause_reading()
    writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    await writer.drain()
    loop = asyncio.get_running_loop()
    start = loop.time()
    try:
        while not streams:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(streams[0].closed.wait(), 10)
        allowed = SEND_TIMEOUT + (len(CHUNK) + (64 + 32) * 1024 + 1024 * 1024) / MIN_SEND_RATE
        assert allowed <= loop.time() - start < allowed + 2
    finally:
        writer.close()


@pytest.fixture
def h2_protocols(monkeypatch):
    """The server's HTTP/2 connections, as they are made."""
    from hypercorn.protocol.h2 import H2Protocol

    protocols = []
    init = H2Protocol.__init__

    def recording_init(self, *args, **kwargs):
        init(self, *args, **kwargs)
        protocols.append(self)

    monkeypatch.setattr(H2Protocol, "__init__", recording_init)
    return protocols


async def test_an_http2_client_that_opens_no_window_is_cut(server, h2_protocols):
    port, streams = server
    reader, writer, connection = await _h2_client(port, window=0)
    _get(connection, b"/")
    writer.write(connection.data_to_send())

    reset = asyncio.Event()

    async def keep_the_connection_alive():  # settings and pings answered, the stream never gets a window
        while data := await reader.read(65535):
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.StreamReset) and event.stream_id == 1:
                    reset.set()
            writer.write(connection.data_to_send())

    talking = asyncio.ensure_future(keep_the_connection_alive())
    try:
        assert SEND_TIMEOUT <= await _cut_after(streams) < 5
        await asyncio.wait_for(reset.wait(), 5)  # the client learns the response is cut short
        (protocol,) = h2_protocols
        for _ in range(100):  # what was buffered for the stream is released
            if not protocol.stream_buffers:
                break
            await asyncio.sleep(0.01)
        assert protocol.stream_buffers == {}
    finally:
        talking.cancel()
        writer.close()


async def test_an_http2_client_reading_gets_the_whole_body(server):
    port, streams = server
    reader, writer, connection = await _h2_client(port, window=65535)
    _get(connection, b"/finite")
    writer.write(connection.data_to_send())
    received, ended = 0, False
    try:
        while not ended:
            data = await asyncio.wait_for(reader.read(65535), 5)
            assert data
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.DataReceived):
                    received += len(event.data)
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                ended = ended or isinstance(event, h2.events.StreamEnded)
            writer.write(connection.data_to_send())
    finally:
        writer.close()

    assert received == FINITE_CHUNKS * len(CHUNK)


async def test_an_http2_response_broken_by_the_upstream_resets_its_stream(server):
    port, _ = server
    reader, writer, connection = await _h2_client(port, window=65535)
    _get(connection, b"/broken")
    writer.write(connection.data_to_send())
    reset = False
    try:
        while not reset:
            data = await asyncio.wait_for(reader.read(65535), 5)
            assert data
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.DataReceived):
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                assert not isinstance(event, h2.events.StreamEnded)
                reset = reset or isinstance(event, h2.events.StreamReset)
            writer.write(connection.data_to_send())
    finally:
        writer.close()


async def test_an_http2_stream_cut_while_its_data_is_flushed_leaves_the_connection_serving(server):
    port, streams = server
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.connect(("127.0.0.1", port))
    reader, writer = await asyncio.open_connection(sock=sock)
    connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
    connection.local_settings = h2.settings.Settings(
        client=True, initial_values={h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: 2**31 - 1}
    )
    connection.initiate_connection()
    connection.increment_flow_control_window(2**31 - 1 - 65535)
    _get(connection, b"/")
    writer.write(connection.data_to_send())
    await writer.drain()
    reader._transport.pause_reading()  # the server's writes block while it flushes the response
    try:
        await _cut_after(streams)
        await asyncio.sleep(0.2)  # the server closes the cut stream meanwhile
        reader._transport.resume_reading()

        connection.send_headers(
            3,
            [(b":method", b"GET"), (b":path", b"/finite"), (b":scheme", b"http"), (b":authority", b"x")],
            end_stream=True,
        )
        writer.write(connection.data_to_send())
        reset, received, ended = False, 0, False
        while not ended:
            data = await asyncio.wait_for(reader.read(65535), 5)
            assert data, "the server closed the connection"
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.StreamReset) and event.stream_id == 1:
                    reset = True
                elif isinstance(event, h2.events.DataReceived) and event.stream_id == 3:
                    received += len(event.data)
                ended = ended or (isinstance(event, h2.events.StreamEnded) and event.stream_id == 3)
            writer.write(connection.data_to_send())
    finally:
        writer.close()

    assert reset
    assert received == FINITE_CHUNKS * len(CHUNK)
