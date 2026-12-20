import asyncio
from contextlib import aclosing, suppress
from typing import TYPE_CHECKING, Optional

from asgiref.typing import ASGIReceiveCallable, ASGISendCallable
from multidict import CIMultiDictProxy

from harp import get_logger
from harp.http.errors import UpstreamDisconnected
from harp.settings import DEFAULT_CLIENT_WRITE_TIMEOUT, DEFAULT_MIN_RESPONSE_BODY_RATE
from harp.utils.bytes import ensure_bytes, header_bytes

if TYPE_CHECKING:
    from harp.http import HttpResponse

logger = get_logger(__name__)

_END = object()


class _ClientGone(Exception):
    """The client disconnected before the end of the response body."""


class _SendTimedOut(Exception):
    """The client did not take a message of the response in time."""


class HttpResponseAsgiBridge:  # todo protocol HttpResponseBridge
    """Implements the ability of sending our HttpResponse object over the asgi protocol.

    A body held in memory goes out in one message. A streamed body goes out chunk by chunk, each chunk sent before the
    next one is read, and its stream is closed once sent or once the client is gone.

    Given ``receive``, the bridge listens for the client's ``http.disconnect`` while it streams: the server may keep
    accepting what is sent to a client that is gone, so without it the whole body would still be read.

    The client must take each message within ``send_timeout`` seconds, plus the time its body takes at
    ``min_send_rate`` bytes per second (``0`` adds nothing). A client that does not is cut: the response ends there,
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
        self._asgi_send = send
        self.asgi_receive = receive
        self.send_timeout = send_timeout
        self.min_send_rate = min_send_rate

    async def asgi_send(self, message):
        """Sends a message, within the time the client is given to take it."""
        timeout = self.send_timeout
        if self.min_send_rate:
            timeout += len(message.get("body", b"")) / self.min_send_rate
        try:
            async with asyncio.timeout(timeout):
                await self._asgi_send(message)
        except TimeoutError:
            raise _SendTimedOut() from None

    async def send(self):
        try:
            await self._send()
        except _SendTimedOut:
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
            # What the client sees depends on the protocol:
            # - HTTP/1.1: the server closes the connection at once, the chunked body is truncated and the client
            #   notices it.
            # - HTTP/2: the stream is reset (see harp.config.adapters.hypercorn).
            # - HTTP/1.0: the body runs until the connection closes, so the client cannot tell it is short.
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
        self.response._headers = CIMultiDictProxy(self.response._headers)

        # prepare headers for asgi
        headers = tuple((header_bytes(k), header_bytes(v)) for k, v in self.response.headers.items())

        # start the response
        await self.asgi_send(
            {
                "type": "http.response.start",
                "status": self.response.status,
                "headers": headers,
            }
        )
