"""The server stops cleanly and in time whatever its clients are doing, on both loops HARP runs on."""

import asyncio
import socket
import sys
from contextlib import suppress

import h2.events
import pytest
from hypercorn.asyncio.worker_context import AsyncioSingleTask
from hypercorn.config import Config

from .hypercorn_server import LARGE, SOON, Client, Server, connection_tasks, headers

GRACEFUL_TIMEOUT = 0.5

WEBSOCKET = (
    b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
    b"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\r\n\r\n"
)


@pytest.fixture(
    params=[
        "asyncio",
        pytest.param("uvloop", marks=pytest.mark.skipif(sys.platform == "win32", reason="no uvloop on this platform")),
    ]
)
def run(request, monkeypatch):
    """Runs a scenario given a started server on each loop, and fails on any exception that only the loop saw.

    The servers of the asyncio loop wait for their connections without a limit once closed, so hypercorn only gets to
    its graceful timeout when the clients leave: that wait is skipped, to cancel connections on this loop too."""

    async def closed_at_once(self):
        pass

    monkeypatch.setattr(asyncio.Server, "wait_closed", closed_at_once)
    monkeypatch.setattr(Config, "graceful_timeout", GRACEFUL_TIMEOUT)
    monkeypatch.setattr(Config, "keep_alive_timeout", 60)

    def run(scenario, app=None):
        unhandled = []

        async def main():
            asyncio.get_running_loop().set_exception_handler(lambda _, context: unhandled.append(context))
            server = Server(app)
            await server.start()
            return await scenario(server)

        loop_factory = pytest.importorskip("uvloop").new_event_loop if request.param == "uvloop" else None
        result = asyncio.run(main(), loop_factory=loop_factory)
        assert not unhandled
        return result

    return run


async def stop(server: Server) -> float:
    """Stops the server, and returns how long it took."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    server.shutdown.set()
    assert await server.stop()
    return loop.time() - start


async def http1(server: Server, request: bytes):
    reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
    writer.write(request)
    return reader, writer


async def http1_unfinished_body(server):
    client = await http1(server, b"POST /read HTTP/1.1\r\nHost: localhost\r\nContent-Length: 900000\r\n\r\nabc")
    await server.reached.wait()
    return client


async def http1_unfinished_chunked_body(server):
    client = await http1(
        server, b"POST /read HTTP/1.1\r\nHost: localhost\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n"
    )
    await server.reached.wait()
    return client


async def http1_waiting_for_its_answer(server):
    client = await http1(server, b"GET /pending HTTP/1.1\r\nHost: localhost\r\n\r\n")
    await server.reached.wait()
    return client


async def http1_answered_early(server):
    reader, writer = await http1(
        server, b"POST /refused HTTP/1.1\r\nHost: localhost\r\nContent-Length: 900000\r\n\r\nabc"
    )
    assert (await asyncio.wait_for(reader.read(), SOON)).endswith(b"refused")
    return reader, writer


async def http1_idle(server):
    reader, writer = await http1(server, b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
    await asyncio.wait_for(reader.readuntil(b"\r\n0\r\n\r\n"), SOON)
    return reader, writer


async def http1_never_reading(server):
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    sock.connect(("127.0.0.1", server.port))
    sock.sendall(b"GET /large HTTP/1.1\r\nHost: localhost\r\n\r\n")
    await asyncio.sleep(0.3)  # the answer fills the buffers
    return sock


async def http2_unfinished_body(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/read", b"POST"), end_stream=False)
    client.connection.send_data(1, b"abc")
    await client.flush()
    await server.reached.wait()
    return client


async def http2_waiting_for_its_answer(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/pending"))
    await server.reached.wait()
    return client


async def http2_waiting_for_several_answers(server):
    client = await Client.connect(server.port)
    for stream_id in (1, 3, 5):
        await client.request(stream_id, headers(b"/pending"))
    await client.request(7, headers())
    assert await client.status(7) == 200
    return client


async def http2_answered_early(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/refused", b"POST"), end_stream=False)
    assert await client.status(1) == 401
    return client


async def http2_idle(server):
    client = await Client.connect(server.port)
    await client.request(1, headers())
    assert await client.status(1) == 200
    return client


async def http2_never_reading(server):
    client = await Client.connect(server.port, window=2 * LARGE, receive_buffer=4096)
    await client.request(1, headers(b"/large"))
    await asyncio.sleep(0.3)  # the answer fills the buffers
    return client


async def http2_opening_no_window(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/large"))
    assert await client.until(lambda event: isinstance(event, h2.events.DataReceived))
    return client


WITH_A_PENDING_REQUEST = [
    http1_unfinished_body,
    http1_unfinished_chunked_body,
    http1_waiting_for_its_answer,
    http1_never_reading,
    http2_unfinished_body,
    http2_waiting_for_its_answer,
    http2_waiting_for_several_answers,
    http2_never_reading,
    http2_opening_no_window,
]
WITHOUT = [http1_answered_early, http1_idle, http2_answered_early, http2_idle]


@pytest.mark.parametrize("connect", WITH_A_PENDING_REQUEST)
def test_a_pending_request_is_given_the_graceful_time_then_cancelled(run, connect):
    async def scenario(server):
        client = await connect(server)
        elapsed = await stop(server)
        del client  # held until there
        return elapsed

    assert GRACEFUL_TIMEOUT * 0.9 < run(scenario) < GRACEFUL_TIMEOUT + 1


@pytest.mark.parametrize("connect", WITHOUT)
def test_a_connection_without_a_pending_request_does_not_delay_the_stop(run, connect):
    async def scenario(server):
        client = await connect(server)
        elapsed = await stop(server)
        del client  # held until there
        return elapsed

    assert run(scenario) < GRACEFUL_TIMEOUT * 0.9


def test_several_clients_at_once_do_not_delay_the_stop_more_than_one(run):
    async def scenario(server):
        clients = [await connect(server) for connect in 3 * (WITH_A_PENDING_REQUEST + WITHOUT)]
        elapsed = await stop(server)
        del clients  # held until there
        return elapsed

    assert run(scenario) < GRACEFUL_TIMEOUT + 2


def test_the_requests_cancelled_by_the_stop_are_answered(run):
    async def scenario(server):
        reader, _ = await http1_unfinished_body(server)
        client = await http2_waiting_for_several_answers(server)
        await stop(server)

        assert (await asyncio.wait_for(reader.read(), SOON)).startswith(b"HTTP/1.1 500")
        await client.until(lambda event: False)  # reads until the end
        statuses = {
            event.stream_id: dict(event.headers)[b":status"]
            for event in client.events
            if isinstance(event, h2.events.ResponseReceived)
        }
        assert statuses == {1: b"500", 3: b"500", 5: b"500", 7: b"200"}

    run(scenario)


def test_a_request_that_completes_within_the_graceful_time_gets_its_whole_answer(run):
    async def scenario(server):
        reader, writer = await http1(server, b"POST /read HTTP/1.1\r\nHost: localhost\r\nContent-Length: 6\r\n\r\nabc")
        client = await http2_waiting_for_its_answer(server)
        stopping = asyncio.ensure_future(stop(server))
        await asyncio.sleep(0.1)
        writer.write(b"def")
        server.answer.set()

        assert (await asyncio.wait_for(reader.read(), SOON)).endswith(b"/read\r\n0\r\n\r\n")
        assert await client.status(1) == 200
        assert await server.bodies.get() == b"abcdef"
        client.leave()
        return await stopping

    assert run(scenario) < GRACEFUL_TIMEOUT


async def websocket_application(scope, receive, send):
    if scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.accept"})
        await asyncio.Event().wait()


async def http1_websocket(server):
    reader, writer = await http1(server, WEBSOCKET)
    assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), SOON)).startswith(b"HTTP/1.1 101")
    return reader, writer


async def http2_websocket(server):
    client = await Client.connect(server.port)
    await client.request(
        1,
        [*headers(method=b"CONNECT"), (b":protocol", b"websocket"), (b"sec-websocket-version", b"13")],
        end_stream=False,
    )
    assert await client.until(lambda event: isinstance(event, h2.events.ResponseReceived))
    return client


@pytest.mark.parametrize("connect", [http1_websocket, http2_websocket])
def test_an_open_websocket_is_given_the_graceful_time_then_closed(run, connect):
    async def scenario(server):
        client = await connect(server)
        elapsed = await stop(server)
        del client  # held until there
        return elapsed

    assert GRACEFUL_TIMEOUT * 0.9 < run(scenario, websocket_application) < GRACEFUL_TIMEOUT + 1


@pytest.mark.parametrize("connect", [http1_idle, http1_answered_early, http2_idle, http2_answered_early])
def test_outside_a_stop_the_idle_timer_closes_the_connection(run, monkeypatch, connect):
    monkeypatch.setattr(Config, "keep_alive_timeout", 0.3)

    async def scenario(server):
        client = await connect(server)
        assert connection_tasks()
        assert await server.released()
        del client  # held until there
        await stop(server)

    run(scenario)


def test_outside_a_stop_a_failure_to_start_the_idle_timer_is_not_hidden(run, monkeypatch, caplog):
    async def scenario(server):
        client = await http1_waiting_for_its_answer(server)

        async def fail(*_):
            raise RuntimeError("unexpected")

        monkeypatch.setattr(AsyncioSingleTask, "restart", fail)
        server.answer.set()
        reader, _ = client
        await asyncio.wait_for(reader.readuntil(b"\r\n0\r\n\r\n"), SOON)
        await stop(server)

    run(scenario)
    assert ["unexpected"] == [str(record.exc_info[1]) for record in caplog.records if record.exc_info]


def test_another_failure_of_a_cancelled_request_is_not_hidden(run, monkeypatch):
    stop_timer = AsyncioSingleTask.stop

    async def fail_in_a_cancelled_request(self):
        await stop_timer(self)
        task = asyncio.current_task()
        if task.cancelling() and task not in connection_tasks():
            raise RuntimeError("unexpected")

    async def scenario(server):
        client = await http1_waiting_for_its_answer(server)
        connections = connection_tasks()
        monkeypatch.setattr(AsyncioSingleTask, "stop", fail_in_a_cancelled_request)
        asyncio.get_running_loop().set_exception_handler(lambda *_: None)
        with suppress(ExceptionGroup):
            await stop(server)
        del client  # held until there
        (failure,) = (task.exception() for task in connections if not task.cancelled() and task.exception())
        assert [str(exc) for exc in failure.exceptions] == ["unexpected"]

    run(scenario)
