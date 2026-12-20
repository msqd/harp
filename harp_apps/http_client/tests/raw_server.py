"""A raw TCP HTTP/1.1 server answering canned bytes, for tests that need a real upstream on a real socket."""

import asyncio
import socket
import ssl
import struct

OK = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"


class RawServer:
    """
    Answers every request with the next reply (the last one repeats), as canned bytes. It records the raw requests, the
    connections opened and the most requests in flight at once.
    """

    def __init__(
        self,
        *replies: bytes | tuple[bytes, ...],
        delay: float = 0,
        part_pause: float = 0.2,
        gate: asyncio.Event | None = None,
        close: bool = False,
        reset: bool = False,
        ssl_context=None,
    ):
        self.replies = list(replies) or [OK]
        self.delay = delay
        self.part_pause = part_pause
        self.gate = gate
        self.close = close
        self.reset = reset
        self.ssl_context = ssl_context
        self.requests: list[bytes] = []
        self.connections = 0
        self.in_flight = 0
        self.max_in_flight = 0
        self._writers: list = []

    async def _read_request(self, reader) -> bytes:
        head = await reader.readuntil(b"\r\n\r\n")
        lowered = head.lower()
        if b"transfer-encoding: chunked" in lowered:
            body = b""
            while True:
                size = int((await reader.readuntil(b"\r\n")).strip(), 16)
                if size == 0:
                    await reader.readuntil(b"\r\n")
                    break
                body += await reader.readexactly(size + 2)
            return head + body
        length = 0
        for line in lowered.split(b"\r\n"):
            if line.startswith(b"content-length:"):
                length = int(line.split(b":")[1])
        return head + (await reader.readexactly(length) if length else b"")

    async def _handle(self, reader, writer):
        self.connections += 1
        self._writers.append(writer)
        try:
            while True:
                self.requests.append(await self._read_request(reader))
                self.in_flight += 1
                self.max_in_flight = max(self.max_in_flight, self.in_flight)
                try:
                    if self.delay:
                        await asyncio.sleep(self.delay)
                    if self.reset:
                        sock = writer.get_extra_info("socket")
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                        break
                    reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
                    parts = (reply,) if isinstance(reply, bytes) else reply  # a tuple is sent in pieces, paused
                    for index, part in enumerate(parts):
                        if index:
                            # the gate, when given, replaces the clock: the test releases the next part itself
                            await (self.gate.wait() if self.gate else asyncio.sleep(self.part_pause))
                        writer.write(part)
                        await writer.drain()
                finally:
                    self.in_flight -= 1
                if self.close or not any(parts):
                    break
        except (asyncio.IncompleteReadError, ConnectionError, ssl.SSLError):
            pass
        finally:
            writer.close()

    async def __aenter__(self):
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0, ssl=self.ssl_context)
        scheme = "https" if self.ssl_context else "http"
        self.url = f"{scheme}://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *exc):
        self._server.close()
        for writer in self._writers:
            writer.transport.abort()  # no TLS shutdown handshake to wait for
        await self._server.wait_closed()
