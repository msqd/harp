"""A request the server cannot handle costs an HTTP/2 connection nothing but that request, and a connection whose tasks
are cancelled, whatever the reason, is released."""

import asyncio
import socket
import struct

import h2.events
import pytest
from hypercorn.events import Closed, RawData
from hypercorn.protocol.h2 import H2Protocol

from .hypercorn_server import LARGE, SOON, Client, connection_tasks, headers

NON_ASCII = "é".encode()
#: A ping the server fails on, see :func:`failing_ping`.
FAILING_PING = b"failing!"


@pytest.fixture
def failing_ping(monkeypatch):
    """Stands for any failure hypercorn does not catch: it cancels every task of the connection."""
    handle = H2Protocol.handle

    async def failing_handle(self, event):
        if isinstance(event, RawData) and FAILING_PING in event.data:
            raise RuntimeError("failing ping")
        await handle(self, event)

    monkeypatch.setattr(H2Protocol, "handle", failing_handle)


def websocket(path: bytes = b"/", *extra):
    return [*headers(path, b"CONNECT"), (b":protocol", b"websocket"), (b"sec-websocket-version", b"13"), *extra]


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


async def _answers_a_ping(client: Client) -> bool:
    client.connection.ping(b"12345678")
    await client.flush()
    return await client.until(lambda e: isinstance(e, h2.events.PingAckReceived)) is not None


def _unrelated(client: Client):
    for stream_id in range(1001, 3003, 2):
        client.connection.prioritize(stream_id)


def _chained(client: Client):
    """Each depends on the one before."""
    for stream_id in range(1003, 2983, 2):
        client.connection.prioritize(stream_id, depends_on=stream_id - 2)


def _looping(client: Client):
    for stream_id in range(1001, 1401, 2):
        client.connection.prioritize(stream_id, depends_on=stream_id + 2)
    client.connection.prioritize(1401, depends_on=1001)


@pytest.mark.parametrize("prioritize", [_unrelated, _chained, _looping])
async def test_priorities_cost_a_connection_nothing(server, prioritize):
    client = await _pending(server)

    prioritize(client)
    await client.flush()
    assert await _answers_a_ping(client)

    await client.request(3, headers())
    assert await client.status(3) == 200
    server.answer.set()
    assert await client.status(1) == 200
    client.leave()
    assert await server.released()


async def test_a_request_carrying_a_priority_is_served(server):
    client = await Client.connect(server.port)
    client.connection.send_headers(1, headers(), end_stream=True, priority_weight=256, priority_depends_on=3)
    await client.flush()

    assert await client.status(1) == 200
    client.leave()


@pytest.mark.parametrize(
    "request_headers, status",
    [
        pytest.param(websocket(b"/?\xff"), 400, id="websocket"),
        pytest.param(headers(b"/pending?\xff"), None, id="reset-at-once"),
    ],
)
async def test_a_query_that_is_not_utf8_leaves_the_pending_requests_alone(server, request_headers, status):
    client = await _pending(server)

    client.connection.send_headers(3, request_headers)
    if status is None:
        client.connection.reset_stream(3)
    await client.flush()
    assert await _answers_a_ping(client)

    await client.request(5, headers())
    assert await client.status(5) == 200
    server.answer.set()
    assert await client.status(1) == 200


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
    assert await server.released()

    assert await server.stop()


async def test_a_failure_no_request_accounts_for_ends_the_connection(monkeypatch, server):
    async def fail(self, stream_id):
        raise RuntimeError("failing window update")

    client = await _pending(server)
    monkeypatch.setattr(H2Protocol, "_window_updated", fail)
    client.connection.increment_flow_control_window(1000)
    await client.flush()

    assert await server.released()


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
