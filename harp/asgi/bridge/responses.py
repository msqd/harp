import asyncio
from contextlib import aclosing, suppress
from typing import TYPE_CHECKING, Optional

from asgiref.typing import ASGIReceiveCallable, ASGISendCallable

from harp import get_logger
from harp.http.errors import UpstreamDisconnected
from harp.http.responses import ReadOnlyResponseHeaders
from harp.settings import DEFAULT_CLIENT_WRITE_TIMEOUT, DEFAULT_MIN_RESPONSE_BODY_RATE
from harp.utils.bytes import ensure_bytes, header_bytes

if TYPE_CHECKING:
    from harp.http import HttpResponse

logger = get_logger(__name__)

_END = object()

#: The largest body a single send hands the server, so that the time a client may take to accept it stays bounded
#: whatever the size of the body (an in-memory or cached body, a large chunk from the upstream).
MAX_SEND_SLICE = 64 * 1024

#: The most a server holds for a client before a send blocks: asyncio's transport write buffer (64 KiB high water
#: mark) and, over HTTP/2, hypercorn's stream buffer (32 KiB). A blocked send waits for the client to take what is
#: buffered ahead of it too, so a client reading at the minimum rate is given the time these bytes take at that rate.
SERVER_BUFFERED_BYTES = (64 + 32) * 1024

#: What the kernel's socket send buffer may hold ahead of the server's buffers, counted up to this much. Linux grows
#: that buffer up to ``net.ipv4.tcp_wmem``'s limit (4 MiB by default) and wakes a blocked writer only once about a third
#: of it is drained: a client reading at the minimum rate over such a buffer needs a little more than the rate.
KERNEL_SEND_BUFFER_ALLOWANCE = 1024 * 1024


class _ClientGone(Exception):
    """The client disconnected before the end of the response body."""


class SendTimedOut(Exception):
    """The client did not take a message of the response in time."""


def _slices(message):
    """The message, its body cut in slices of :data:`MAX_SEND_SLICE` bytes at most, each but the last one followed by
    more body."""
    body = message.get("body", b"")
    if message["type"] != "http.response.body" or len(body) <= MAX_SEND_SLICE:
        yield message
        return
    view = memoryview(body)
    for start in range(0, len(body), MAX_SEND_SLICE):
        last = start + MAX_SEND_SLICE >= len(body)
        more_body = message.get("more_body", False) if last else True
        yield {**message, "body": bytes(view[start : start + MAX_SEND_SLICE]), "more_body": more_body}


def send_deadline(
    length: int,
    *,
    send_timeout: float = DEFAULT_CLIENT_WRITE_TIMEOUT,
    min_send_rate: float = DEFAULT_MIN_RESPONSE_BODY_RATE,
) -> float:
    """Seconds a client is given to take ``length`` bytes: ``send_timeout``, plus the time these bytes,
    :data:`SERVER_BUFFERED_BYTES` and :data:`KERNEL_SEND_BUFFER_ALLOWANCE` take at ``min_send_rate`` bytes per second
    (``0`` adds nothing)."""
    if not min_send_rate:
        return send_timeout
    return send_timeout + (length + SERVER_BUFFERED_BYTES + KERNEL_SEND_BUFFER_ALLOWANCE) / min_send_rate


def timed_send(
    send: ASGISendCallable,
    *,
    send_timeout: float = DEFAULT_CLIENT_WRITE_TIMEOUT,
    min_send_rate: float = DEFAULT_MIN_RESPONSE_BODY_RATE,
) -> ASGISendCallable:
    """Wraps ``send`` so that the client takes each message within ``send_timeout`` seconds, plus the time its body,
    :data:`SERVER_BUFFERED_BYTES` and :data:`KERNEL_SEND_BUFFER_ALLOWANCE` take at ``min_send_rate`` bytes per second
    (``0`` adds nothing), else :class:`SendTimedOut` is raised. A body is sent in slices of :data:`MAX_SEND_SLICE`
    bytes at most, each timed on its own: a client that does not read is cut in a time that does not grow with the size
    of the body."""

    async def send_in_time(message):
        for part in _slices(message):
            timeout = send_deadline(len(part.get("body", b"")), send_timeout=send_timeout, min_send_rate=min_send_rate)
            try:
                async with asyncio.timeout(timeout):
                    await send(part)
            except TimeoutError:
                raise SendTimedOut() from None

    return send_in_time


class HttpResponseAsgiBridge:  # todo protocol HttpResponseBridge
    """Implements the ability of sending our HttpResponse object over the asgi protocol.

    A body held in memory goes out at once. A streamed body goes out chunk by chunk, each chunk sent before the next one
    is read, and its stream is closed once sent or once the client is gone.

    Given ``receive``, the bridge listens for the client's ``http.disconnect`` while it streams: the server may keep
    accepting what is sent to a client that is gone, so without it the whole body would still be read.

    Messages are sent through :func:`timed_send`. A client too slow to take one is cut: the response ends there,
    without its final message, as when the upstream breaks the body, and its stream is closed."""

    def __init__(
        self,
        response: "HttpResponse",
        send: ASGISendCallable,
        receive: Optional[ASGIReceiveCallable] = None,
        *,
        send_timeout: float = DEFAULT_CLIENT_WRITE_TIMEOUT,
        min_send_rate: float = DEFAULT_MIN_RESPONSE_BODY_RATE,
    ):
        self.response = response
        self.asgi_send = timed_send(send, send_timeout=send_timeout, min_send_rate=min_send_rate)
        self.asgi_receive = receive

    async def send(self):
        try:
            await self._send()
        except SendTimedOut:
            logger.warning(
                "Client too slow to take the response, cut after the send timeout.",
                transaction=self.response.headers.get("x-request-id"),
            )

    async def _send(self):
        if hasattr(self.response, "_body"):
            await self._send_start()
            await self.asgi_send({"type": "http.response.body", "body": ensure_bytes(self.response.body)})
            return

        stream = self.response.stream
        client_gone = asyncio.ensure_future(self._client_gone()) if self.asgi_receive else None
        try:
            await self._send_start()
            async with aclosing(aiter(stream)) as chunks:
                while (chunk := await self._next_chunk(chunks, client_gone)) is not _END:
                    if chunk:
                        await self.asgi_send({"type": "http.response.body", "body": chunk, "more_body": True})
            await self.asgi_send({"type": "http.response.body", "body": b""})
        except _ClientGone:
            pass
        except UpstreamDisconnected:
            # The upstream cut the body of a response already started, and the transaction is recorded. Ending the
            # call without the final message, instead of raising, keeps the server from logging a traceback for it.
            # The client notices the body is short: the server resets the connection (HTTP/1.1, HTTP/1.0) or the
            # stream (HTTP/2), see harp.config.adapters.hypercorn.
            pass
        finally:
            if client_gone is not None:
                client_gone.cancel()
            await stream.aclose()

    async def _client_gone(self):
        while (await self.asgi_receive())["type"] != "http.disconnect":
            pass

    @staticmethod
    async def _next_chunk(chunks, client_gone: Optional[asyncio.Future]):
        """The next chunk of the body, or :data:`_END`. Raises :class:`_ClientGone` if the client leaves first, after
        interrupting the read, so the upstream is not read any further."""
        if client_gone is None:
            return await anext(chunks, _END)
        read = asyncio.ensure_future(anext(chunks, _END))
        await asyncio.wait({read, client_gone}, return_when=asyncio.FIRST_COMPLETED)
        if read.done():
            return read.result()
        read.cancel()
        with suppress(asyncio.CancelledError):
            await read
        raise _ClientGone()

    async def _send_start(self):
        # set the headers as read only
        self.response._headers = ReadOnlyResponseHeaders(self.response._headers)

        # prepare headers for asgi
        headers = tuple((header_bytes(k), header_bytes(v)) for k, v in self.response.headers.multi_items())

        # start the response
        await self.asgi_send(
            {
                "type": "http.response.start",
                "status": self.response.status,
                "headers": headers,
            }
        )
