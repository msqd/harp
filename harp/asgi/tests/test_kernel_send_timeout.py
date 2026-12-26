"""A client that stops reading a response is cut after the send timeout, over HTTP/1.1 and HTTP/2, through the server
HARP runs: the response stream is closed and the server ends the stream. A client that reads gets the whole body. A
connection whose client reads nothing at all is released: reset at once when its HTTP/1.1 response is cut, else once
what is buffered for it has waited as long as a part of a response may."""

import asyncio
import errno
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


#: What a client reading at the minimum rate is given for what the server holds once a response is sent.
DRAIN_TIMEOUT = SEND_TIMEOUT + ((64 + 32) * 1024 + 1024 * 1024) / MIN_SEND_RATE


class ChunksStream(AsyncByteStream):
    def __init__(self, count=None, *, broken=False, until=None, chunk=CHUNK):
        self.count = count
        self.chunk = chunk
        self.broken = broken
        self.until = until
        self.produced = 0
        self.ended = asyncio.Event()
        self.closed = asyncio.Event()

    async def __aiter__(self):
        while self.count is None or self.produced < self.count:
            if self.until is not None and await self.until():
                self.ended.set()
                return
            self.produced += 1
            yield self.chunk
        if self.broken:
            raise UpstreamDisconnected("the upstream went away")

    async def aclose(self):
        self.closed.set()


@pytest.fixture
def connections(monkeypatch):
    """The server's TCP connections, as they are made."""
    from hypercorn.asyncio.tcp_server import TCPServer

    servers = []
    init = TCPServer.__init__

    def recording_init(self, *args, **kwargs):
        init(self, *args, **kwargs)
        servers.append(self)

    monkeypatch.setattr(TCPServer, "__init__", recording_init)
    return servers


@pytest.fixture
async def server(connections):
    streams = []

    async def server_holds_bytes():
        """Whether the server holds bytes its client did not take, and still does once the kernel had the time to take
        more of them: the kernel's buffers are full. The first connection probed the port."""
        transport = connections[-1].writer.transport
        if not transport.get_write_buffer_size():
            return False
        await asyncio.sleep(0.05)
        return transport.get_write_buffer_size() > 0

    async def controller(request: HttpRequest):
        response = HttpResponse(b"")
        if request.path == "/broken":
            response.stream = ChunksStream(1, broken=True)
        elif request.path == "/until-held":  # the response ends once the server holds bytes the client did not take
            # a fixed send buffer: the kernel cannot grow it and take back what the server holds
            connections[-1].writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
            response.stream = ChunksStream(until=server_holds_bytes, chunk=b"x" * 8192)  # too small to block a send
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
    limits = SimpleNamespace(client_write_timeout=SEND_TIMEOUT, min_response_body_rate=MIN_SEND_RATE)
    system = SimpleNamespace(binds=[Bind("127.0.0.1", port)], asgi_app=kernel, config={"proxy": limits})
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


async def _reset_after(sock) -> float:
    """Seconds until the server resets the connection, the client reading nothing of what it was sent."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    while sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) != errno.ECONNRESET:
        assert loop.time() - start < 10, "the server holds the connection"
        await asyncio.sleep(0.02)
    return loop.time() - start


async def _h2_client(port: int, *, window: int):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
    connection.local_settings = h2.settings.Settings(
        client=True, initial_values={h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: window}
    )
    connection.initiate_connection()
    return reader, writer, connection


def _get(connection, path: bytes, *, stream_id: int = 1):
    connection.send_headers(
        stream_id,
        [(b":method", b"GET"), (b":path", path), (b":scheme", b"http"), (b":authority", b"x")],
        end_stream=True,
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
        with pytest.raises(ConnectionResetError):  # the server resets the connection: the body is not complete
            await asyncio.wait_for(reader.read(), 5)
    finally:
        writer.close()


async def test_an_http1_connection_whose_response_is_cut_is_reset_at_once(server):
    # default kernel buffers: megabytes are held for the client, the server drops them instead of waiting for it
    port, streams = server
    with socket.create_connection(("127.0.0.1", port)) as sock:
        sock.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        while not streams:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(streams[0].closed.wait(), 10)
        assert await _reset_after(sock) < 0.5


def _until_held_request(*, keep_alive: bool) -> bytes:
    return b"GET /until-held HTTP/1.1\r\nHost: x\r\n" + (b"" if keep_alive else b"Connection: close\r\n") + b"\r\n"


@pytest.mark.parametrize("keep_alive", [False, True])
async def test_an_http1_connection_closed_with_bytes_held_for_its_client_is_reset_after_the_drain_timeout(
    server, monkeypatch, keep_alive
):
    # the response is complete, but its last bytes wait for a client that reads nothing: the server closes the
    # connection when asked to (connection: close) or once it is idle, and resets it when the client did not take them
    from hypercorn.config import Config

    monkeypatch.setattr(Config, "keep_alive_timeout", 0.1)
    port, streams = server
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)  # a fixed window: what is held stays held
        sock.connect(("127.0.0.1", port))
        sock.sendall(_until_held_request(keep_alive=keep_alive))
        while not streams:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(streams[0].ended.wait(), 10)
        assert DRAIN_TIMEOUT <= await _reset_after(sock) < DRAIN_TIMEOUT + 1


async def test_an_http1_client_taking_what_is_held_in_time_gets_the_whole_response_and_a_close(server):
    port, streams = server
    errors = []
    asyncio.get_running_loop().set_exception_handler(lambda loop, context: errors.append(context))
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    reader._transport.pause_reading()
    writer.write(_until_held_request(keep_alive=False))
    try:
        while not streams:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(streams[0].ended.wait(), 10)
        reader._transport.resume_reading()
        response = await asyncio.wait_for(reader.read(), 5)  # no reset: the whole response, then the end
        assert response.endswith(b"\r\n0\r\n\r\n")
        await asyncio.sleep(DRAIN_TIMEOUT)  # the drain timeout passes on a connection closed already
    finally:
        writer.close()
    assert errors == []


@pytest.mark.parametrize("keep_alive, half_closed", [(False, False), (True, False), (False, True), (True, True)])
async def test_an_http1_connection_drained_by_its_client_leaves_no_drain_timer_behind(
    server, monkeypatch, keep_alive, half_closed
):
    # a slow but honest client takes what was held for it: the connection closes, and the timer that would have reset
    # it, scheduled once whichever ways the server closes it, is cancelled instead of keeping the connection's objects
    # alive until the drain timeout. A client may close its side once its response is sent.
    from hypercorn.config import Config

    from harp.config.adapters.hypercorn import _reset

    monkeypatch.setattr(Config, "keep_alive_timeout", 0.1)
    loop = asyncio.get_running_loop()
    timers, call_later = [], loop.call_later

    def recording_call_later(delay, callback, *args, **kwargs):
        handle = call_later(delay, callback, *args, **kwargs)
        if callback is _reset:
            timers.append(handle)
        return handle

    monkeypatch.setattr(loop, "call_later", recording_call_later)
    port, streams = server
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        sock.connect(("127.0.0.1", port))
        sock.setblocking(False)
        await loop.sock_sendall(sock, _until_held_request(keep_alive=keep_alive))
        while not streams:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(streams[0].ended.wait(), 10)
        if half_closed:
            sock.shutdown(socket.SHUT_WR)
        await asyncio.sleep(0.3)  # the server closes the connection, keep-alive or not, with bytes held
        assert timers
        while await asyncio.wait_for(loop.sock_recv(sock, 65536), 5):
            pass
    (timer,) = timers
    for _ in range(50):
        if timer.cancelled():
            break
        await asyncio.sleep(0.02)
    assert timer.cancelled()


@pytest.mark.parametrize("version", [b"1.0", b"1.1"])
async def test_an_http1_response_broken_by_the_upstream_resets_the_connection(server, version):
    # the client tells the body is short, HTTP/1.0 included, whose body would otherwise end where the connection does
    port, _ = server
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"GET /broken HTTP/" + version + b"\r\nHost: x\r\n\r\n")
    try:
        with pytest.raises(ConnectionResetError):
            while await asyncio.wait_for(reader.read(65536), 5):
                pass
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


async def test_an_http2_connection_whose_client_reads_nothing_is_reset_after_the_drain_timeout(server):
    # a large window, then nothing read: the reset of the cut stream cannot be sent, the connection is reset instead
    port, streams = server
    with socket.create_connection(("127.0.0.1", port)) as sock:
        connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
        connection.local_settings = h2.settings.Settings(
            client=True, initial_values={h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: 2**31 - 1}
        )
        connection.initiate_connection()
        connection.increment_flow_control_window(2**31 - 1 - 65535)
        _get(connection, b"/")
        sock.sendall(connection.data_to_send())
        while not streams:
            await asyncio.sleep(0.01)
        await asyncio.wait_for(streams[0].closed.wait(), 10)
        assert DRAIN_TIMEOUT <= await _reset_after(sock) < DRAIN_TIMEOUT + 1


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
