"""Cleartext HTTP/2 upgrades (``Upgrade: h2c``) are ignored and served over HTTP/1.1 (RFC 9113 §3.1, RFC 9110 §7.8),
while HTTP/2 prior knowledge and WebSocket upgrades continue to work."""

import asyncio
import base64
import hashlib

import h2.events
import pytest

from .hypercorn_server import SOON, Client, Server, headers

H2C_HEADERS = b"Connection: Upgrade, HTTP2-Settings\r\nUpgrade: h2c\r\nHTTP2-Settings: AAMAAABkAAQCAAAAAAIAAAAA\r\n"
WEBSOCKET_KEY = b"dGhlIHNhbXBsZSBub25jZQ=="
WEBSOCKET_ACCEPT = base64.b64encode(hashlib.sha1(WEBSOCKET_KEY + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())


async def _send_http1(port: int, raw: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(raw)
        await writer.drain()
        async with asyncio.timeout(SOON):
            return await reader.read()
    finally:
        writer.close()
        await writer.wait_closed()


async def _read_http1_response(reader: asyncio.StreamReader) -> tuple[bytes, bytes]:
    head = await reader.readuntil(b"\r\n\r\n")
    lower = head.lower()
    if b"\r\ncontent-length: " in lower:
        raw_len = lower.split(b"\r\ncontent-length: ", 1)[1].split(b"\r\n", 1)[0]
        body = await reader.readexactly(int(raw_len))
        return head, body
    if b"\r\ntransfer-encoding: chunked" in lower:
        body = bytearray()
        while True:
            size_line = await reader.readuntil(b"\r\n")
            size = int(size_line.strip().split(b";", 1)[0], 16)
            if size == 0:
                await reader.readuntil(b"\r\n")
                break
            body += await reader.readexactly(size)
            await reader.readexactly(2)
        return head, bytes(body)
    return head, await reader.read()


@pytest.mark.parametrize("upgrade", [b"h2c", b"H2C"])
async def test_h2c_upgrade_is_answered_over_http1(server, upgrade):
    reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
    try:
        writer.write(
            b"GET /hello HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Connection: Upgrade, HTTP2-Settings\r\n"
            b"Upgrade: " + upgrade + b"\r\n"
            b"HTTP2-Settings: AAMAAABkAAQCAAAAAAIAAAAA\r\n"
            b"\r\n"
        )
        await writer.drain()
        async with asyncio.timeout(SOON):
            head, body = await _read_http1_response(reader)
            assert head.startswith(b"HTTP/1.1 200")
            assert body == b"/hello"

            # The connection stays usable for normal HTTP/1.1 requests.
            writer.write(b"GET /next HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            await writer.drain()
            head2, body2 = await _read_http1_response(reader)
            assert head2.startswith(b"HTTP/1.1 200")
            assert body2 == b"/next"
    finally:
        writer.close()
        await writer.wait_closed()


@pytest.mark.parametrize(
    "framing, payload",
    [
        pytest.param(b"Content-Length: 14\r\n", b"hello-h2c-body", id="content-length"),
        pytest.param(b"Transfer-Encoding: chunked\r\n", b"5\r\nhello\r\n9\r\n-h2c-body\r\n0\r\n\r\n", id="chunked"),
    ],
)
async def test_h2c_upgrade_with_body_is_served_once_with_complete_body(framing, payload):
    received: list[bytes] = []

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        body = bytearray()
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        received.append(bytes(body))
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": bytes(body)})

    server = Server(app=app)
    await server.start()
    try:
        response = await _send_http1(
            server.port,
            b"POST /echo HTTP/1.1\r\n"
            b"Host: localhost\r\n" + H2C_HEADERS + framing + b"Connection: close\r\n" + b"\r\n" + payload,
        )
        assert response.startswith(b"HTTP/1.1 200")
        assert response.endswith(b"\r\n\r\nhello-h2c-body")
        assert received == [b"hello-h2c-body"]
    finally:
        assert await server.stop()


async def test_http2_prior_knowledge_still_works(server):
    client = await Client.connect(server.port)
    try:
        await client.request(1, headers(b"/prior"))
        assert await client.status(1) == 200
        data = b"".join(
            event.data for event in client.events if isinstance(event, h2.events.DataReceived) and event.stream_id == 1
        )
        assert data == b"/prior"
    finally:
        client.leave()


async def test_websocket_upgrade_still_works():
    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        assert scope["type"] == "websocket"
        assert (await receive())["type"] == "websocket.connect"
        await send({"type": "websocket.accept"})
        await receive()

    server = Server(app=app)
    await server.start()
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
        try:
            writer.write(
                b"GET /ws HTTP/1.1\r\n"
                b"Host: localhost\r\n"
                b"Connection: Upgrade\r\n"
                b"Upgrade: websocket\r\n"
                b"Sec-WebSocket-Version: 13\r\n"
                b"Sec-WebSocket-Key: " + WEBSOCKET_KEY + b"\r\n"
                b"\r\n"
            )
            await writer.drain()
            async with asyncio.timeout(SOON):
                head = await reader.readuntil(b"\r\n\r\n")
            assert head.startswith(b"HTTP/1.1 101")
            assert b"upgrade: websocket\r\n" in head.lower()
            assert b"sec-websocket-accept: " + WEBSOCKET_ACCEPT.lower() + b"\r\n" in head.lower()
            assert WEBSOCKET_ACCEPT in head
        finally:
            writer.close()
            await writer.wait_closed()
    finally:
        assert await server.stop()
