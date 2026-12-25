"""A request body the application does not read costs neither its connection nor what the connection holds: the answer
goes out whole, the rest of the body is discarded, and a body cut midway is never taken for a complete one."""

import asyncio

import h2.events
import pytest
from hypercorn.config import Config

from harp.http import ClientDisconnected

from .hypercorn_server import LARGE, SOON, Client, Server, connection_tasks, headers

#: Far more than the server queues for an application that does not read (10 chunks of 64 KiB at most).
UPLOAD = 4 * 1024 * 1024
CHUNK = 16384


async def post(port: int, path: str = "/refused", *, length: int = UPLOAD, sent: bytes = b""):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Length: {length}\r\n\r\n".encode() + sent)
    return reader, writer


async def upload(client: Client, stream_id: int, size: int, *, end_stream=True):
    """Sends a body as fast as the server's windows let it."""
    while size:
        async with asyncio.timeout(SOON):
            while not (window := client.connection.local_flow_control_window(stream_id)):
                data = await client.reader.read(65536)
                assert data, "the server closed the connection"
                client.events += client.connection.receive_data(data)
        part = min(size, window, CHUNK)
        size -= part
        client.connection.send_data(stream_id, b"x" * part, end_stream=end_stream and not size)
        await client.flush()


@pytest.mark.parametrize("path, status", [("/refused", b"401"), ("/refused-for-good", b"413")])
async def test_http1_a_client_still_sending_gets_the_whole_answer_then_the_end_of_the_connection(
    monkeypatch, server, path, status
):
    monkeypatch.setattr(Config, "keep_alive_timeout", SOON)
    size = 8 * UPLOAD  # more than the buffers of the kernel hold
    reader, writer = await post(server.port, path, length=size)

    # reads nothing before all is sent, as most HTTP/1.1 clients do
    async with asyncio.timeout(10):
        for _ in range(size // CHUNK):
            writer.write(b"x" * CHUNK)
            await writer.drain()
        answer = await reader.read()

    assert answer.startswith(b"HTTP/1.1 " + status) and answer.endswith(b"\r\n\r\nrefused")
    writer.close()
    assert await server.released(within=10)


async def test_http1_a_large_answer_reaches_a_client_that_sends_everything_first(monkeypatch, server):
    monkeypatch.setattr(Config, "keep_alive_timeout", SOON)
    reader, writer = await post(server.port, "/large", length=LARGE)

    async with asyncio.timeout(SOON):
        for _ in range(LARGE // CHUNK):
            writer.write(b"x" * CHUNK)
            await writer.drain()
        # by its length: whether the server then closes depends on how much of the body the buffers of the kernel held
        head = await reader.readuntil(b"\r\n\r\n")
        await reader.readexactly(LARGE)

    assert head.startswith(b"HTTP/1.1 200")
    assert f"\r\ncontent-length: {LARGE}\r\n".encode() in head.lower()
    writer.close()


async def test_http1_a_connection_is_reused_after_an_answer_given_without_reading_a_body_received_whole(server):
    reader, writer = await post(server.port, length=4, sent=b"body")
    async with asyncio.timeout(SOON):
        assert (await reader.readuntil(b"refused")).startswith(b"HTTP/1.1 401")
        writer.write(b"GET /next HTTP/1.1\r\nHost: localhost\r\n\r\n")
        assert (await reader.readuntil(b"/next\r\n0\r\n\r\n")).startswith(b"HTTP/1.1 200")
    writer.close()


@pytest.mark.parametrize("sent", [0, CHUNK, UPLOAD // 2], ids=["nothing", "a-chunk", "more-than-is-queued"])
async def test_http1_a_client_that_never_ends_its_body_is_released(server, sent):
    reader, writer = await post(server.port, sent=b"x" * sent)
    async with asyncio.timeout(SOON):
        assert (await reader.read()).endswith(b"refused")

    assert await server.released()
    writer.close()


async def test_http1_a_request_sent_after_a_refused_body_is_not_served_and_keeps_nothing(server):
    reader, writer = await post(server.port, sent=b"x" * (UPLOAD // 2))
    async with asyncio.timeout(SOON):
        assert (await reader.read()).endswith(b"refused")
        writer.write(b"x" * (UPLOAD // 2))
        await writer.drain()
        for _ in range(5):
            await asyncio.sleep(0.01)  # each read on its own
            writer.write(b"GET /pending HTTP/1.1\r\nHost: localhost\r\n\r\n")

    assert await server.released()
    assert not server.reached.is_set()


async def test_http1_a_client_that_keeps_sending_is_released(server):
    reader, writer = await post(server.port, length=10**12)

    async def send_forever():
        while True:
            writer.write(b"x" * CHUNK)
            await writer.drain()

    sending = asyncio.ensure_future(send_forever())
    assert await server.released()
    (outcome,) = await asyncio.gather(sending, return_exceptions=True)
    assert isinstance(outcome, ConnectionError)


async def test_http1_the_server_stops_while_a_refused_body_arrives(monkeypatch, server):
    monkeypatch.setattr(Config, "keep_alive_timeout", 60)
    reader, writer = await post(server.port, sent=b"x" * (UPLOAD // 2))
    async with asyncio.timeout(SOON):
        assert (await reader.read()).endswith(b"refused")

    assert await server.stop()
    writer.close()


@pytest.mark.parametrize("path", [b"/refused", b"/large"])
async def test_http2_the_connection_outlives_a_body_nobody_reads(server, path):
    client = await Client.connect(server.port, window=2 * LARGE)
    await client.request(1, headers(b"/pending"))
    await client.request(3, headers(path, b"POST"), end_stream=False)

    await upload(client, 3, UPLOAD)

    assert await client.status(3) == {b"/refused": 401, b"/large": 200}[path]
    client.connection.ping(b"12345678")
    await client.request(5, headers())
    assert await client.until(lambda e: isinstance(e, h2.events.PingAckReceived))
    assert await client.status(5) == 200
    server.answer.set()
    assert await client.status(1) == 200
    client.leave()
    assert await server.released()


async def test_http2_a_large_answer_goes_out_whatever_the_client_uploads(server):
    # the answer needs the windows the client opens, read by the task the unread body blocked
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/large", b"POST"), end_stream=False)
    await upload(client, 1, UPLOAD)

    received = 0
    async with asyncio.timeout(SOON):
        while received < LARGE:
            for event in client.events:
                if isinstance(event, h2.events.DataReceived):
                    received += len(event.data)
                    client.connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
            await client.flush()
            client.events = client.connection.receive_data(await client.reader.read(65536))
    client.leave()


async def test_http2_a_client_that_never_ends_its_body_is_released(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/refused", b"POST"), end_stream=False)
    await upload(client, 1, 20 * CHUNK, end_stream=False)
    assert await client.status(1) == 401

    assert await server.released()


async def test_http2_a_client_leaving_during_its_upload_is_released(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/refused", b"POST"), end_stream=False)
    for _ in range(3):
        client.connection.send_data(1, b"x" * CHUNK)
    await client.flush()
    client.leave()

    assert await server.released()


async def test_http2_a_stopping_server_answers_the_pending_requests_beside_a_refused_body(monkeypatch, server):
    monkeypatch.setattr(Config, "keep_alive_timeout", 60)
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/pending"))
    await client.request(3, headers(b"/refused", b"POST"), end_stream=False)
    await upload(client, 3, 20 * CHUNK, end_stream=False)
    assert await client.status(3) == 401

    server.shutdown.set()
    await asyncio.sleep(0.1)
    await upload(client, 3, CHUNK, end_stream=False)  # in as many parts as the window of the stream asks for
    client.connection.ping(b"12345678")
    await client.flush()
    # answered once what was sent before it is read: the server got the refused part while stopping
    assert await client.until(lambda e: isinstance(e, h2.events.PingAckReceived))
    server.answer.set()

    assert await client.status(1) == 200
    assert await server.stop()


@pytest.mark.parametrize("sent", [CHUNK, UPLOAD // 2], ids=["a-chunk", "more-than-is-queued"])
async def test_http1_a_body_cut_midway_is_never_complete(server, sent):
    _, writer = await post(server.port, "/read", sent=b"x" * sent)
    await server.reached.wait()
    writer.close()
    await asyncio.sleep(0.1)  # the client is gone before its body is read
    server.answer.set()

    assert isinstance(await asyncio.wait_for(server.bodies.get(), SOON), ClientDisconnected)
    assert await server.released()


@pytest.mark.parametrize("size", [1, 40], ids=["a-frame", "more-than-is-queued"])
async def test_http2_a_body_cut_midway_is_never_complete(server, size):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/read", b"POST"), end_stream=False)
    for _ in range(size):
        client.connection.send_data(1, b"x" * 100)
    client.connection.reset_stream(1)
    await client.flush()
    await server.reached.wait()
    await asyncio.sleep(0.1)
    server.answer.set()

    assert isinstance(await asyncio.wait_for(server.bodies.get(), SOON), ClientDisconnected)
    client.leave()
    assert await server.released()


@pytest.mark.parametrize("sent", [b"whole", b"x" * UPLOAD], ids=["small", "more-than-is-queued"])
async def test_http1_a_client_that_leaves_once_its_body_is_sent_has_its_request_served(server, sent):
    _, writer = await post(server.port, "/read", length=len(sent), sent=sent)
    await server.reached.wait()
    writer.close()  # once all is sent
    await asyncio.sleep(0.1)
    server.answer.set()

    assert await asyncio.wait_for(server.bodies.get(), SOON) == sent


async def test_http2_a_client_that_leaves_once_its_body_is_sent_has_its_request_served(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/read", b"POST"), end_stream=False)
    client.connection.send_data(1, b"whole", end_stream=True)
    await client.flush()
    await server.reached.wait()
    client.leave()
    await asyncio.sleep(0.1)
    server.answer.set()

    assert await asyncio.wait_for(server.bodies.get(), SOON) == b"whole"


async def test_a_body_read_late_is_received_whole(server):
    client = await Client.connect(server.port)
    await client.request(1, headers(b"/read", b"POST"), end_stream=False)
    uploading = asyncio.ensure_future(upload(client, 1, UPLOAD))
    await server.reached.wait()
    await asyncio.sleep(0.1)
    server.answer.set()
    await uploading

    assert await client.status(1) == 200
    assert await server.bodies.get() == b"x" * UPLOAD
    client.leave()


async def test_what_is_queued_for_an_application_that_does_not_read_is_bounded(server):
    _, writer = await post(server.port, "/read", length=8 * LARGE)
    await server.reached.wait()
    with pytest.raises(TimeoutError):  # beyond what the buffers of the kernel hold
        async with asyncio.timeout(2):
            for _ in range(8 * LARGE // CHUNK):
                writer.write(b"x" * CHUNK)
                await writer.drain()
    writer.transport.abort()


@pytest.fixture
async def serve(monkeypatch):
    """Serves an application other than HARP's kernel."""
    monkeypatch.setattr(Config, "keep_alive_timeout", 0.2)
    servers = []

    async def start(app) -> Server:
        servers.append(server := Server(app))
        await server.start()
        return server

    yield start
    for server in servers:
        await server.stop()
        for task in connection_tasks():
            task.cancel()


async def test_a_websocket_whose_messages_nobody_reads_is_released(serve):
    left = asyncio.Event()

    async def app(scope, receive, send):
        if scope["type"] != "websocket":
            return
        await receive()
        await send({"type": "websocket.accept"})
        await left.wait()

    server = await serve(app)
    reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
    writer.write(
        b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
        b"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\r\n\r\n"
    )
    await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), SOON)
    writer.write(b"\x81\x81\x00\x00\x00\x00x" * 50)  # one-letter messages
    await writer.drain()
    await asyncio.sleep(0.1)
    writer.close()
    left.set()

    assert await server.released()


async def test_a_body_read_after_the_answer_started_is_never_cut_short_unnoticed(serve):
    outcome = asyncio.get_running_loop().create_future()

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await asyncio.sleep(0.1)  # time for the body to pile up
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
        await asyncio.sleep(0.2)
        size = 0
        while (message := await receive())["type"] == "http.request":
            size += len(message["body"])
            if not message["more_body"]:
                break
        outcome.set_result((message["type"], size))

    server = await serve(app)
    _, writer = await post(server.port, sent=b"x" * UPLOAD)
    await writer.drain()
    writer.close()

    last, size = await asyncio.wait_for(outcome, SOON)
    assert last == "http.disconnect"
    assert 0 < size < UPLOAD


async def test_an_application_that_answered_early_is_told_at_once_that_the_request_is_over(monkeypatch, serve):
    over = asyncio.Event()

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})
        while (await receive())["type"] != "http.disconnect":
            pass
        over.set()

    server = await serve(app)
    monkeypatch.setattr(Config, "keep_alive_timeout", 60)
    _, writer = await post(server.port, sent=b"x")

    await asyncio.wait_for(over.wait(), SOON)
    writer.close()


async def test_an_application_told_that_the_client_left_is_told_so_again(serve):
    messages = asyncio.Queue()

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        for _ in range(3):
            await messages.put((await receive())["type"])

    server = await serve(app)
    _, writer = await post(server.port, length=10, sent=b"cut")
    writer.close()

    received = [await asyncio.wait_for(messages.get(), SOON) for _ in range(3)]
    assert received == ["http.request", "http.disconnect", "http.disconnect"]
