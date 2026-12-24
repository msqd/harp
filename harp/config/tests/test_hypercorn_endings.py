"""However a client leaves, its connection ends without an exception, and a connection with no request left is closed by
its keep-alive timeout, never one with requests, on both loops HARP runs on."""

import asyncio
import errno
import gc
import re
import socket
import struct
from contextlib import suppress
from unittest.mock import Mock

import h2.events
import pytest
from hypercorn.asyncio.tcp_server import TCPServer
from hypercorn.config import Config
from hypercorn.events import RawData
from hypercorn.protocol import ProtocolWrapper

from harp.config.adapters import hypercorn as adapter
from harp.config.adapters.hypercorn import DRAIN_TIMER

from .hypercorn_server import LARGE, Client, Server, connection_tasks, headers

KEEP_ALIVE = 0.5
#: The time given to what must happen, far more than it takes: the machine running the tests may be busy.
BOUND = 10
PART = b"x" * 65536
NON_ASCII = "é".encode()


@pytest.fixture(autouse=True)
def keep_alive_timeout(run, monkeypatch):
    monkeypatch.setattr(Config, "keep_alive_timeout", KEEP_ALIVE)


def connections() -> list[TCPServer]:
    loop = asyncio.get_running_loop()  # not what is left of another test
    return [obj for obj in gc.get_objects() if isinstance(obj, TCPServer) and obj.loop is loop]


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
            for writer in server_writers():  # a small send buffer, so that the kernel stops taking it at once
                writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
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
def test_a_client_that_is_gone_ends_its_connection_without_an_exception(serve, errors, caplog, connect, error):
    async def scenario(server, app):
        client = await connect(server, app)
        await asyncio.sleep(0.05)
        lose(client, error)
        assert await server.released(within=BOUND)
        del client  # held until there

    serve(scenario)
    assert not errors()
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


@pytest.fixture
def logger(monkeypatch):
    logger = Mock()
    monkeypatch.setattr(adapter, "logger", logger)
    return logger


@pytest.fixture
def errors(logger):
    """What the adapter logs of the connections that fail: the errors of each."""
    return lambda: [call.kwargs["errors"] for call in logger.error.call_args_list]


#: What a server fails on when it handles a part received that holds it, see :func:`failure`.
FAILING = b"failing!"


@pytest.fixture
def failure(monkeypatch):
    """Stands for any failure of the server while it handles what it receives, held until the event returned is set."""
    held = asyncio.Event()
    handle = ProtocolWrapper.handle

    async def fail(self, event):
        if isinstance(event, RawData) and FAILING in event.data:
            await held.wait()
            raise RuntimeError(f"a message that can hold a path: {event.data}")
        await handle(self, event)

    monkeypatch.setattr(ProtocolWrapper, "handle", fail)
    return held


async def http1_failing(server, app):
    return await http1(server, FAILING)


async def http1_failing_during_a_request(server, app):
    sock = await http1(server, request("/unanswered", "POST", "Content-Length: 100"))
    await app.answering.wait()
    await asyncio.get_running_loop().sock_sendall(sock, FAILING)
    return sock


async def http2_failing_during_a_request(server, app):
    client = await http2(server, b"/unanswered")
    await app.answering.wait()
    client.connection.ping(FAILING)
    await client.flush()
    return client


async def http2_failing_during_a_download(server, app):
    client = await http2_downloading(server, app)
    client.connection.ping(FAILING)
    await client.flush()
    return client


@pytest.mark.parametrize(
    "connect",
    [
        http1_failing,
        http1_failing_during_a_request,
        http2_failing_during_a_request,
        http2_failing_during_a_download,
    ],
)
def test_a_failure_ends_its_connection_only_and_is_logged_without_its_message(serve, logger, errors, failure, connect):
    async def scenario(server, app):
        tasks = asyncio.all_tasks()
        client = await connect(server, app)
        failure.set()
        async with asyncio.timeout(BOUND):
            while not errors():
                await asyncio.sleep(0.01)
        assert await server.released(within=BOUND)
        async with asyncio.timeout(BOUND):
            while asyncio.all_tasks() - tasks:
                await asyncio.sleep(0.01)
        sock = await http1(server, request("/"))
        await read_until(sock, b"ok")
        del client  # held until there

    serve(scenario)
    (call,) = logger.error.call_args_list
    assert list(call.kwargs) == ["errors"]
    assert "a message that can hold a path" not in repr(logger.method_calls)
    ((error,),) = errors()
    assert re.fullmatch(r"RuntimeError at .*test_hypercorn_endings\.py:\d+", error)


def test_a_failure_during_a_stop_leaves_the_requests_of_the_other_connections_alone(run, monkeypatch, errors, failure):
    monkeypatch.setattr(Config, "graceful_timeout", 20)

    async def scenario(server):
        failing = await http2_failing_during_a_request(server, server.app)
        server.app.answering.clear()
        sock = await http1(server, request("/pending"))
        await server.app.answering.wait()
        server.shutdown.set()
        await asyncio.sleep(0.1)
        failure.set()
        async with asyncio.timeout(BOUND):
            while not errors():
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)  # the time for the server to end on it
        server.app.answer.set()

        assert (await read_to_the_end(sock)).endswith(b"ok")
        assert await server.stop(within=BOUND)
        del failing  # held until there

    run(scenario, Application())
    assert len(errors()) == 1


def websocket(protocol: bytes) -> bytes:
    lines = ["Connection: Upgrade", "Upgrade: websocket", "Sec-WebSocket-Version: 13", "Sec-WebSocket-Key: AAAA"]
    return request("/", "GET", *lines)[:-2] + b"Sec-WebSocket-Protocol: " + protocol + b"\r\n\r\n"


H2C = request("/", "GET", "Connection: Upgrade, HTTP2-Settings", "Upgrade: h2c", "HTTP2-Settings: AAMAAABkAAQAAP__")


async def http1_malformed_websocket(server):
    return await http1(server, websocket(NON_ASCII))


async def http2_malformed_websocket(server):
    client = await Client.connect(server.port)
    malformed = [
        (b":protocol", b"websocket"),
        (b"sec-websocket-version", b"13"),
        (b"sec-websocket-protocol", NON_ASCII),
    ]
    await client.request(1, [*headers(method=b"CONNECT"), *malformed], end_stream=False)
    return client


async def http1_h2c_upgrade(server):
    return await http1(server, H2C)


def test_http1_a_websocket_with_a_malformed_header_is_refused(serve, errors):
    async def scenario(server, app):
        sock = await http1_malformed_websocket(server)
        assert (await read_to_the_end(sock)).startswith(b"HTTP/1.1 400")
        assert await server.released(within=BOUND)

    serve(scenario)
    assert not errors()


def test_http2_a_websocket_with_a_malformed_header_is_refused(serve, errors):
    async def scenario(server, app):
        client = await http2_malformed_websocket(server)
        assert await client.status(1, within=BOUND) == 400
        assert await closed_after(client) < KEEP_ALIVE + 5

    serve(scenario)
    assert not errors()


@pytest.mark.parametrize("connect", [http1_malformed_websocket, http2_malformed_websocket, http1_h2c_upgrade])
def test_a_request_the_server_fails_on_during_a_stop_does_not_fail_the_stop(run, monkeypatch, errors, connect):
    received, held = asyncio.Event(), asyncio.Event()
    handle = ProtocolWrapper.handle

    async def handle_during_the_stop(self, event):
        if isinstance(event, RawData) and event.data:
            received.set()
            await held.wait()
        await handle(self, event)

    monkeypatch.setattr(ProtocolWrapper, "handle", handle_during_the_stop)
    monkeypatch.setattr(Config, "graceful_timeout", 20)

    async def scenario(server):
        client = await connect(server)
        await asyncio.wait_for(received.wait(), BOUND)
        server.shutdown.set()
        await asyncio.sleep(0.1)
        held.set()
        assert await server.stop(within=BOUND)
        del client  # held until there

    run(scenario, Application())
    assert len(errors()) == (connect is http1_h2c_upgrade)


@pytest.mark.parametrize(
    "connect",
    [
        http1_idle,
        http1_answered_early,
        http1_failing_during_a_request,
        http2_idle,
        http2_failing_during_a_request,
        http2_failing_during_a_download,
    ],
)
def test_a_failure_of_the_closing_itself_releases_the_connection(serve, monkeypatch, errors, failure, connect):
    async def fail(self):
        raise ValueError("a failure of the closing")

    async def scenario(server, app):
        monkeypatch.setattr(TCPServer, "_close", fail)
        client = await connect(server, app)
        writers = server_writers()  # held: collected, they would be closed
        failure.set()
        assert await server.released(within=BOUND)
        await asyncio.sleep(0.05)
        assert all(writer.get_extra_info("socket").fileno() == -1 for writer in writers)
        del client  # held until there

    serve(scenario)
    assert errors() and all(re.match("ValueError at ", failed[0]) for failed in errors())


def test_a_failure_of_the_closing_cancels_the_drain_timer(serve, monkeypatch, errors):
    async def fail(self):
        raise ValueError("a failure of the closing")

    async def scenario(server, app):
        sock = await http1(server, request("/held"), receive_buffer=4096)
        async with asyncio.timeout(BOUND):  # started by the keep-alive timeout, the client reading nothing
            while not (timers := [getattr(obj, DRAIN_TIMER) for obj in connections() if hasattr(obj, DRAIN_TIMER)]):
                await asyncio.sleep(0.01)
        monkeypatch.setattr(asyncio.StreamWriter, "wait_closed", fail)
        lose(sock, errno.ETIMEDOUT)
        assert await server.released(within=BOUND)
        assert [timer.cancelled() for timer in timers] == [True]

    serve(scenario)
    assert len(errors()) == 1


def test_every_failure_of_a_connection_is_logged_with_what_led_to_it():
    def fail(error):
        raise error

    try:
        try:
            fail(KeyError("first"))
        finally:
            raise ExceptionGroup("", [ValueError("no traceback"), ExceptionGroup("", [OSError("nested")])])
    except ExceptionGroup as exc:
        found = adapter._origins(exc)

    assert sorted(error.partition(" at ")[0] for error in found) == ["KeyError", "OSError", "ValueError"]


def test_a_connection_cancelled_is_not_a_failure(serve, errors):
    async def scenario(server, app):
        sock = await http1(server, request("/unanswered"))
        await app.answering.wait()
        (task,) = (
            task
            for task in connection_tasks()
            if task.get_coro().cr_frame.f_locals["writer"].get_extra_info("peername") == sock.getsockname()
        )
        task.cancel()
        await asyncio.wait({task}, timeout=BOUND)
        assert task.cancelled()

    serve(scenario)
    assert not errors()
