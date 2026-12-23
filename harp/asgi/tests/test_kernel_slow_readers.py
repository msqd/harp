"""A client reading a response steadily at the minimum rate, or just above it, gets the whole body over HTTP/1.1 and
HTTP/2, through the server HARP runs, whatever the size of the chunks the body comes in. A blocked send waits for what
the server buffered ahead of it too, so a reader at the rate must not be held to one message's time alone.

The server's kernel send buffer is kept small here. With the kernel's default buffers, an HTTP/1.1 reader needs more
than the rate (see the proxy documentation): too long to measure in the suite, the allowance made for it is tested in
test_kernel_send_timeout."""

import asyncio
import socket
from types import SimpleNamespace

import h2.config
import h2.connection
import h2.events
import h11
import pytest
from httpx import AsyncByteStream

from harp.asgi.kernel import ASGIKernel
from harp.config.adapters.hypercorn import HypercornAdapter
from harp.controllers import DefaultControllerResolver
from harp.http import HttpRequest, HttpResponse
from harp.utils.network import Bind, get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator

SEND_TIMEOUT = 0.2
MIN_RATE = 128 * 1024
BODY_SIZE = 384 * 1024
READ_SIZE = 1024


class BodyStream(AsyncByteStream):
    def __init__(self, chunk_size: int):
        self.chunk_size = chunk_size

    async def __aiter__(self):
        for _ in range(BODY_SIZE // self.chunk_size):
            yield b"x" * self.chunk_size


@pytest.fixture
def small_server_buffers(monkeypatch):
    """The server's kernel buffers hold little, as on a real network: what does not fit waits in the server's own
    buffers, and a send blocks until the client has taken what is ahead of it. On the loopback, the kernel would
    otherwise take the whole body at once."""
    from hypercorn.config import Config

    create_sockets = Config.create_sockets

    def create_small_sockets(self):
        sockets = create_sockets(self)
        for sock in sockets.insecure_sockets:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)  # inherited by accepted connections
        return sockets

    monkeypatch.setattr(Config, "create_sockets", create_small_sockets)


@pytest.fixture
async def server(small_server_buffers):
    async def controller(request: HttpRequest):
        response = HttpResponse(b"")
        response.stream = BodyStream(int(request.path.strip("/")))
        return response

    kernel = ASGIKernel(
        resolver=DefaultControllerResolver(default_controller=controller),
        send_timeout=SEND_TIMEOUT,
        min_send_rate=MIN_RATE,
    )
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    shutdown = asyncio.Event()
    port = get_available_network_port()
    limits = SimpleNamespace(client_write_timeout=SEND_TIMEOUT, min_response_body_rate=MIN_RATE)
    system = SimpleNamespace(binds=[Bind("127.0.0.1", port)], asgi_app=kernel, config={"proxy": limits})
    running = asyncio.ensure_future(HypercornAdapter(system).serve(shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
    try:
        yield port
    finally:
        shutdown.set()
        await asyncio.wait_for(running, 10)


async def _connect(port: int):
    """A connection whose client buffers next to nothing: what the server sends waits for the reader."""
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.connect(("127.0.0.1", port))
    sock.setblocking(False)
    return await asyncio.open_connection(sock=sock, limit=READ_SIZE)


class Pace:
    """Reads at ``rate`` bytes per second on average, never ahead of it."""

    def __init__(self, rate: float):
        self.rate = rate
        self.loop = asyncio.get_running_loop()
        self.start = self.loop.time()
        self.read = 0

    async def took(self, size: int):
        self.read += size
        delay = self.start + self.read / self.rate - self.loop.time()
        if delay > 0:
            await asyncio.sleep(delay)


async def _read_http1(port: int, path: bytes, rate: float) -> int:
    reader, writer = await _connect(port)
    client = h11.Connection(our_role=h11.CLIENT)
    writer.write(client.send(h11.Request(method="GET", target=path, headers=[("Host", "x")])))
    writer.write(client.send(h11.EndOfMessage()))
    pace, received = Pace(rate), 0
    try:
        while True:
            event = client.next_event()
            if event is h11.NEED_DATA:
                data = await asyncio.wait_for(reader.read(READ_SIZE), 5)
                client.receive_data(data)
                await pace.took(len(data))
            elif isinstance(event, h11.Data):
                received += len(event.data)
            elif isinstance(event, (h11.EndOfMessage, h11.ConnectionClosed)):
                return received if isinstance(event, h11.EndOfMessage) else -1
    except h11.RemoteProtocolError:  # the server hung up mid body: the client was cut
        return -1
    finally:
        writer.close()


async def _read_http2(port: int, path: bytes, rate: float) -> int:
    reader, writer = await _connect(port)
    connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=True))
    connection.initiate_connection()
    connection.send_headers(
        1, [(b":method", b"GET"), (b":path", path), (b":scheme", b"http"), (b":authority", b"x")], end_stream=True
    )
    writer.write(connection.data_to_send())
    pace, received = Pace(rate), 0
    try:
        while True:
            data = await asyncio.wait_for(reader.read(READ_SIZE), 5)
            if not data:
                return -1
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.DataReceived):
                    received += len(event.data)
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.StreamEnded):
                    return received
                elif isinstance(event, h2.events.StreamReset):
                    return -1
            writer.write(connection.data_to_send())
            await pace.took(len(data))
    finally:
        writer.close()


@pytest.mark.parametrize("chunk_size", [1024, 128 * 1024], ids=["small-chunks", "large-chunks"])
@pytest.mark.parametrize("rate", [MIN_RATE, MIN_RATE * 1.1], ids=["at-the-rate", "just-above-the-rate"])
@pytest.mark.parametrize("read", [_read_http1, _read_http2], ids=["http1", "h2c"])
async def test_a_steady_reader_at_the_minimum_rate_gets_the_whole_body(server, read, rate, chunk_size):
    assert await read(server, f"/{chunk_size}".encode(), rate) == BODY_SIZE
