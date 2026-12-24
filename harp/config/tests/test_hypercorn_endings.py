"""However a client leaves, its connection ends without an exception, and a connection with no request left is closed by
its keep-alive timeout, never one with requests, on both loops HARP runs on."""

import asyncio
import errno
import gc
import socket
import struct
from contextlib import suppress

import h2.events
import pytest
from hypercorn.asyncio.tcp_server import TCPServer
from hypercorn.config import Config

from harp.config.adapters.hypercorn import DRAIN_TIMER

from .hypercorn_server import LARGE, Client, Server, connection_tasks, headers

KEEP_ALIVE = 0.5
#: The time given to what must happen, far more than it takes: the machine running the tests may be busy.
BOUND = 10
PART = b"x" * 65536


@pytest.fixture(autouse=True)
def keep_alive_timeout(run, monkeypatch):
    monkeypatch.setattr(Config, "keep_alive_timeout", KEEP_ALIVE)


def connections() -> list[TCPServer]:
    return [obj for obj in gc.get_objects() if isinstance(obj, TCPServer)]


def server_writers() -> list[asyncio.StreamWriter]:
    return [task.get_coro().cr_frame.f_locals["writer"] for task in connection_tasks()]


class Application:
    """Ends as HARP does: without the final message once told that its client left (``/unanswered`` before the response
    starts, ``/streaming`` and ``/large`` after), or when the upstream breaks (``/cut``)."""

    def __init__(self):
        self.answer = asyncio.Event()
        self.answering = asyncio.Event()
        self.left = asyncio.Event()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return
        path = scope["path"]
        if path == "/pending":
            self.answering.set()
            await self.answer.wait()
        if path == "/unanswered":
            self.answering.set()
            await self._disconnected(receive)
            return
        if path == "/refused":
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"7")]})
            await send({"type": "http.response.body", "body": b"refused"})
            return
        size = {"/large": LARGE, "/streaming": LARGE, "/cut": LARGE}.get(path, 2)
        length = [] if path == "/held" else [(b"content-length", str(size).encode())]
        await send({"type": "http.response.start", "status": 200, "headers": length})
        if path in ("/cut", "/streaming"):
            await send({"type": "http.response.body", "body": b"x", "more_body": True})
            self.answering.set()
            if path == "/streaming":
                await self._disconnected(receive)
            else:
                await self.answer.wait()
            return
        if path == "/held":
            while not any(writer.transport.get_write_buffer_size() for writer in server_writers()):
                await send({"type": "http.response.body", "body": b"x" * 49152, "more_body": True})
                await asyncio.sleep(0.05)  # the time for the kernel to take it, as long as it can
            await send({"type": "http.response.body", "body": b""})
            return
        if path == "/large":
            left = asyncio.ensure_future(self._disconnected(receive))
            for _ in range(LARGE // len(PART)):
                if left.done():
                    return
                await send({"type": "http.response.body", "body": PART, "more_body": True})
                self.answering.set()
                await asyncio.sleep(0.001)  # as reading the next part from an upstream would
            left.cancel()
            await send({"type": "http.response.body", "body": b""})
            return
        await send({"type": "http.response.body", "body": b"ok"})

    async def _disconnected(self, receive):
        while (await receive())["type"] != "http.disconnect":
            pass
        self.left.set()


@pytest.fixture
def serve(run):
    """Runs a scenario given the server and its application, then checks that the server stops at once."""

    def serve(scenario):
        async def with_application(server):
            app = server.app
            await scenario(server, app)
            assert await server.stop(within=BOUND)

        run(with_application, Application())

    return serve


def reset(client: Client | socket.socket):
    """As a client that is killed: what it is sent from there is refused."""
    sock = client.writer.get_extra_info("socket") if isinstance(client, Client) else client
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    if isinstance(client, Client):
        client.writer.transport.abort()
    else:
        sock.close()


def request(path: str, method: str = "GET", *extra: str) -> bytes:
    return "\r\n".join([f"{method} {path} HTTP/1.1", "Host: localhost", *extra, "", ""]).encode()


EARLY = request("/refused", "POST", "Content-Length: 900000") + b"abc"


async def http1(server: Server, *requests: bytes, receive_buffer: int | None = None) -> socket.socket:
    sock = socket.socket()
    if receive_buffer:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, receive_buffer)
    sock.setblocking(False)
    loop = asyncio.get_running_loop()
    await loop.sock_connect(sock, ("127.0.0.1", server.port))
    await loop.sock_sendall(sock, b"".join(requests))
    return sock


async def read_until(sock, end: bytes) -> bytes:
    received = b""
    async with asyncio.timeout(BOUND):
        while not received.endswith(end):
            data = await asyncio.get_running_loop().sock_recv(sock, 65536)
            assert data, received
            received += data
    return received


async def read_to_the_end(sock) -> bytes:
    received = b""
    async with asyncio.timeout(BOUND):
        while data := await asyncio.get_running_loop().sock_recv(sock, 65536):
            received += data
    return received


async def http2(server: Server, *paths: bytes, method: bytes = b"GET", end_stream: bool = True, **options) -> Client:
    """A client that sent a request to each path, on streams 1, 3, 5..."""
    client = await Client.connect(server.port, **options)
    for index, path in enumerate(paths):
        await client.request(2 * index + 1, headers(path, method), end_stream=end_stream)
    return client


async def give_up(client: Client, *stream_ids: int):
    for stream_id in stream_ids:
        client.connection.reset_stream(stream_id)
    await client.flush()


async def closed_after(client: Client) -> float:
    """The seconds the server takes to close the connection of a client that stays silent."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    async with asyncio.timeout(BOUND):
        while await client.reader.read(65536):
            pass
    return loop.time() - start


def lose(client: Client | socket.socket, error: int):
    """What the loop does when the network tells it that the client is gone."""
    sock = client.writer.get_extra_info("socket") if isinstance(client, Client) else client
    (writer,) = (writer for writer in server_writers() if writer.get_extra_info("peername") == sock.getsockname())
    writer.transport.abort()
    writer.transport.get_protocol().connection_lost(OSError(error, "the client is gone"))


async def http1_answered_early(server, app):
    sock = await http1(server, EARLY)
    await read_until(sock, b"refused")
    return sock


async def http1_idle(server, app):
    sock = await http1(server, request("/"))
    await read_until(sock, b"ok")
    return sock


async def http1_downloading(server, app):
    sock = await http1(server, request("/large"))
    await app.answering.wait()
    return sock


async def http1_with_a_second_request_waiting(server, app):
    sock = await http1(server, request("/large"), request("/"))
    await app.answering.wait()
    return sock


async def http1_with_an_upgrade_refused(server, app):
    sock = await http1(server, request("/large", "GET", "Upgrade: h3"))
    await app.answering.wait()
    return sock


async def http2_answered_early(server, app):
    client = await http2(server, b"/refused", method=b"POST", end_stream=False)
    assert await client.status(1, within=BOUND) == 401
    return client


async def http2_idle(server, app):
    client = await http2(server, b"/")
    assert await client.status(1, within=BOUND) == 200
    return client


async def http2_downloading(server, app):
    client = await http2(server, b"/large", b"/large", window=2 * LARGE, receive_buffer=4096)
    await app.answering.wait()
    return client


@pytest.mark.parametrize("error", [errno.ENOTCONN, errno.ETIMEDOUT, errno.EHOSTUNREACH], ids=errno.errorcode.get)
@pytest.mark.parametrize(
    "connect",
    [
        http1_answered_early,
        http1_idle,
        http1_downloading,
        http1_with_a_second_request_waiting,
        http1_with_an_upgrade_refused,
        http2_answered_early,
        http2_idle,
        http2_downloading,
    ],
)
def test_a_client_that_is_gone_ends_its_connection_without_an_exception(serve, caplog, connect, error):
    async def scenario(server, app):
        client = await connect(server, app)
        await asyncio.sleep(0.05)
        lose(client, error)
        assert await server.released(within=BOUND)
        del client  # held until there

    serve(scenario)
    assert not [record for record in caplog.records if record.exc_info]


async def go_silent(client):
    pass


async def leave_at_once(client):
    reset(client)


async def leave_after_5_ms(client):
    await asyncio.sleep(0.005)
    reset(client)


async def leave_after_60_ms(client):
    await asyncio.sleep(0.06)
    reset(client)


async def close_half(client):
    if isinstance(client, Client):
        client.writer.write_eof()
    else:
        client.shutdown(socket.SHUT_WR)


async def send_more(client):
    if isinstance(client, Client):
        client.connection.send_data(1, b"more", end_stream=False)
        await client.flush()
    else:
        await asyncio.get_running_loop().sock_sendall(client, b"more")


@pytest.mark.parametrize(
    "leave", [leave_at_once, leave_after_5_ms, leave_after_60_ms, close_half, go_silent, send_more]
)
@pytest.mark.parametrize("connect", [http1_answered_early, http2_answered_early])
def test_whatever_a_client_does_after_an_early_answer_its_connection_ends(serve, connect, leave):
    async def scenario(server, app):
        async def client():
            client = await connect(server, app)  # got the whole answer
            await leave(client)
            return client

        clients = await asyncio.gather(*(client() for _ in range(10)))
        assert await server.released(within=BOUND)
        del clients  # held until there

    serve(scenario)


@pytest.mark.parametrize(
    "connect",
    [
        http1_downloading,
        http1_with_a_second_request_waiting,
        http1_with_an_upgrade_refused,
        http2_downloading,
    ],
)
def test_a_client_leaving_during_a_download_is_released(serve, connect):
    async def scenario(server, app):
        reset(await connect(server, app))
        await asyncio.wait_for(app.left.wait(), BOUND)
        assert await server.released(within=BOUND)

    serve(scenario)


@pytest.mark.parametrize(
    "requests",
    [[request("/cut"), request("/")], [request("/cut", "GET", "Upgrade: h3")], [request("localhost:1", "CONNECT")]],
    ids=["second-request", "upgrade", "connect"],
)
def test_http1_a_cut_response_releases_the_connection_whatever_came_with_its_request(serve, requests):
    async def scenario(server, app):
        sock = await http1(server, *requests)
        app.answer.set()
        with suppress(ConnectionResetError):
            await read_to_the_end(sock)
        assert await server.released(within=BOUND)

    serve(scenario)


def test_http1_a_second_request_waiting_does_not_delay_the_stop(run, monkeypatch):
    monkeypatch.setattr(Config, "graceful_timeout", 20)

    async def scenario(server):
        sock = await http1(server, request("/pending"), request("/"))
        await server.app.answering.wait()
        server.shutdown.set()
        await asyncio.sleep(0.1)
        server.app.answer.set()
        assert (await read_to_the_end(sock)).endswith(b"ok")
        assert await server.stop(within=BOUND)

    run(scenario, Application())


def test_the_drain_timer_is_cancelled_when_the_closing_fails(serve):
    async def scenario(server, app):
        sock = await http1(server, request("/held", "GET", "Connection: close"), receive_buffer=4096)
        async with asyncio.timeout(BOUND):
            while not (timers := [getattr(obj, DRAIN_TIMER) for obj in connections() if hasattr(obj, DRAIN_TIMER)]):
                await asyncio.sleep(0.01)
        lose(sock, errno.ETIMEDOUT)
        assert await server.released(within=BOUND)
        assert [timer.cancelled() for timer in timers] == [True]

    serve(scenario)


def test_http2_a_connection_without_any_request_is_closed(serve):
    async def scenario(server, app):
        client = await http2(server)
        await client.flush()
        assert await closed_after(client) < KEEP_ALIVE + 5

    serve(scenario)


@pytest.mark.parametrize("stream_ids", [(1,), (1, 3, 5)], ids=["one", "several"])
@pytest.mark.parametrize("path", [b"/unanswered", b"/streaming", b"/large"], ids=["before", "after", "full-window"])
def test_http2_a_connection_whose_requests_are_all_reset_is_closed(serve, path, stream_ids):
    async def scenario(server, app):
        client = await http2(server, *[path] * len(stream_ids))
        await app.answering.wait()
        await asyncio.sleep(0.1)
        await give_up(client, *stream_ids)
        assert KEEP_ALIVE * 0.5 < await closed_after(client) < KEEP_ALIVE + 5
        assert await server.released(within=BOUND)

    serve(scenario)


def test_http2_a_refused_websocket_leaves_the_connection_idle(serve):
    async def scenario(server, app):
        client = await Client.connect(server.port)
        await client.request(1, [*headers(method=b"CONNECT"), (b":protocol", b"websocket")], end_stream=False)
        assert await client.status(1, within=BOUND) == 400
        assert await closed_after(client) < KEEP_ALIVE + 5

    serve(scenario)


def test_http1_a_refused_websocket_ends_the_connection(serve):
    async def scenario(server, app):
        sock = await http1(server, request("/", "GET", "Connection: Upgrade", "Upgrade: websocket"))
        assert (await read_to_the_end(sock)).startswith(b"HTTP/1.1 400")
        assert await server.released(within=BOUND)

    serve(scenario)


def test_http1_data_sent_before_the_websocket_is_accepted_ends_the_connection_and_its_application(run):
    left = asyncio.Event()

    async def app(scope, receive, send):
        if scope["type"] == "websocket":
            while (await receive())["type"] != "websocket.disconnect":
                pass
            left.set()

    async def scenario(server):
        sock = await http1(
            server,
            request(
                "/",
                "GET",
                "Connection: Upgrade",
                "Upgrade: websocket",
                "Sec-WebSocket-Version: 13",
                "Sec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==",
            ),
            b"too early",
        )
        assert (await read_to_the_end(sock)).startswith(b"HTTP/1.1 400")
        await asyncio.wait_for(left.wait(), BOUND)
        assert await server.stop(within=BOUND)

    run(scenario, app)


@pytest.mark.parametrize("path", [b"/unanswered", b"/streaming", b"/large"], ids=["before", "after", "full-window"])
def test_http2_a_stream_reset_beside_a_request_costs_it_nothing(serve, path):
    async def scenario(server, app):
        client = await http2(server, path, b"/pending")
        await app.answering.wait()
        await asyncio.sleep(0.1)
        await give_up(client, 1)
        await asyncio.wait_for(app.left.wait(), BOUND)
        await asyncio.sleep(KEEP_ALIVE * 3)  # no timeout while a request is in progress
        app.answer.set()
        assert await client.status(3, within=BOUND) == 200
        assert KEEP_ALIVE * 0.5 < await closed_after(client) < KEEP_ALIVE + 5

    serve(scenario)


def test_http2_a_stream_reset_beside_a_large_download_leaves_it_whole(serve):
    async def scenario(server, app):
        client = await http2(server, b"/streaming", b"/large", window=2 * LARGE)
        await app.answering.wait()
        await give_up(client, 1)
        assert await client.status(3, within=BOUND) == 200
        size = sum(len(e.data) for e in client.events if isinstance(e, h2.events.DataReceived) and e.stream_id == 3)
        assert size == LARGE

    serve(scenario)


def test_http2_a_request_sent_after_a_reset_is_served(serve):
    async def scenario(server, app):
        client = await http2(server, b"/streaming")
        await app.answering.wait()
        await give_up(client, 1)
        await asyncio.sleep(KEEP_ALIVE / 5)
        await client.request(3, headers(b"/pending"))
        await asyncio.sleep(KEEP_ALIVE * 3)  # the timeout started by the reset does not end the new request
        app.answer.set()
        assert await client.status(3, within=BOUND) == 200
        assert KEEP_ALIVE * 0.5 < await closed_after(client) < KEEP_ALIVE + 5

    serve(scenario)


def test_http2_resetting_a_stream_already_answered_does_not_keep_the_connection(serve, monkeypatch):
    monkeypatch.setattr(Config, "keep_alive_timeout", 3)

    async def scenario(server, app):
        client = await http2_answered_early(server, app)
        await asyncio.sleep(2)
        await give_up(client, 1)
        assert await closed_after(client) < 2

    serve(scenario)
