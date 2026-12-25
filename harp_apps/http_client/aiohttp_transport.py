import asyncio
import os
import socket
import ssl
import struct
import sys
from typing import AsyncIterator, NamedTuple, Optional, Union

import aiohttp
import certifi
import httpx
import yarl
from aiohttp import hdrs
from aiohttp.client_proto import ResponseHandler
from aiohttp.payload import AsyncIterablePayload, BytesPayload
from multidict import CIMultiDict

from harp.utils.bytes import HEADER_ENCODING
from .bodies import release_body

# What httpx's default transport allows.
DEFAULT_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=None, keepalive_expiry=5.0)


#: What aiohttp's parser accepts of a response head. Its defaults (8190 bytes a line or field, 128 headers) refuse
#: responses httpx takes. The product bounds the memory a hostile upstream can make one response hold (about 4 MiB).
MAX_LINE_SIZE = MAX_FIELD_SIZE = 16384
MAX_HEADERS = 256

#: How much of a request body is written at once: aiohttp waits for the socket past that much.
BODY_PART_SIZE = 65536


def _is_encodable(host: bytes) -> bool:
    """Whether name resolution takes this host name: not with an empty label, nor one over 63 characters."""
    try:
        host.decode("ascii").encode("idna")
    except UnicodeError:
        return False
    return True


def _translate(exc: BaseException, request: httpx.Request) -> httpx.TransportError:
    """The httpx exception the proxy knows how to answer for, for what aiohttp raised."""
    if isinstance(exc, aiohttp.http_exceptions.HttpProcessingError):  # also a body broken mid-way
        return httpx.RemoteProtocolError(str(exc) or type(exc).__name__, request=request)
    if isinstance(exc, UnicodeError) and not _is_encodable(request.url.raw_host):
        return httpx.ConnectError(f"The host name cannot be resolved: {exc}", request=request)
    if isinstance(exc, ValueError) and not isinstance(exc, aiohttp.ClientError):  # request preparation refused
        return httpx.LocalProtocolError(str(exc) or type(exc).__name__, request=request)
    if isinstance(exc, aiohttp.ConnectionTimeoutError):
        return httpx.ConnectTimeout(str(exc), request=request)
    if isinstance(exc, (asyncio.TimeoutError, aiohttp.ServerTimeoutError)):
        return httpx.ReadTimeout(str(exc), request=request)
    if isinstance(exc, aiohttp.ClientConnectorError):
        return httpx.ConnectError(str(exc), request=request)
    if isinstance(exc, (aiohttp.ServerDisconnectedError, aiohttp.ClientPayloadError, aiohttp.ClientResponseError)):
        return httpx.RemoteProtocolError(str(exc) or type(exc).__name__, request=request)
    if isinstance(exc, aiohttp.ClientOSError):
        return httpx.ReadError(str(exc), request=request)
    return httpx.TransportError(str(exc) or type(exc).__name__, request=request)


#: tcpi_last_ack_recv, tcpi_bytes_acked and tcpi_notsent_bytes, in the `struct tcp_info` of linux/tcp.h.
_TCP_INFO = struct.Struct("=56xI60xQ16xI")


class _Sent(NamedTuple):
    """What the Linux kernel tells of the bytes given to a socket."""

    since_acknowledged: float  # seconds since the upstream last acknowledged some
    acknowledged: int  # bytes
    unsent: int  # bytes

    @classmethod
    def of(cls, transport: Optional[asyncio.BaseTransport]) -> Optional["_Sent"]:
        """None on the other systems, or once the socket is closed."""
        if sys.platform != "linux" or transport is None:
            return None
        try:
            info = transport.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, _TCP_INFO.size)
            since_acknowledged, acknowledged, unsent = _TCP_INFO.unpack(info)
        except (AttributeError, OSError, ValueError, struct.error):  # ValueError: a closed uvloop socket
            return None
        return cls(since_acknowledged / 1000, acknowledged, unsent)


class _Protocol(ResponseHandler):
    """
    aiohttp's connection, bounding every wait for the upstream until the response head: aiohttp only counts the read
    timeout from the end of the request to the first interim (1xx) response.

    It runs while the upstream takes no more of the request, and once the request is written. It does not while the
    request waits for its client. As with httpx, whatever the upstream sends restarts it. So does what its system
    acknowledges of the request, where the kernel tells: megabytes can be left to read in the socket, which alone says
    nothing before a large room is free.
    """

    _awaits_head = False
    _writes_request = False
    _acknowledged = 0  # when the wait started

    def set_response_params(self, **params) -> None:  # a request starts
        self._awaits_head = self._writes_request = True
        super().set_response_params(**params)
        self._bound_the_wait()

    def pause_writing(self) -> None:
        super().pause_writing()
        self._bound_the_wait()

    def resume_writing(self) -> None:
        super().resume_writing()
        self._bound_the_wait()

    def start_timeout(self) -> None:  # the request is written
        self._writes_request = False
        if self._awaits_head:
            self._bound_the_wait()
        else:
            super().start_timeout()

    def feed_data(self, data, size: int = 0) -> None:
        message, _ = data
        if message.code >= 200:
            self._awaits_head = False
        super().feed_data(data, size)

    def data_received(self, data: bytes) -> None:
        super().data_received(data)
        self._bound_the_wait()

    def eof_received(self) -> None:
        super().eof_received()
        self._bound_the_wait()  # the connection is not lost before the upstream reads what is left to send

    def _bound_the_wait(self) -> None:
        if self._awaits_head and self.exception() is None:
            if self._writes_request and not self.writing_paused:
                self._drop_timeout()
            else:
                self._reschedule_timeout()
                if sent := _Sent.of(self.transport):
                    self._acknowledged = sent.acknowledged

    def _on_read_timeout(self) -> None:
        if self._awaits_head and (sent := _Sent.of(self.transport)) and sent.acknowledged > self._acknowledged:
            left = self._read_timeout - sent.since_acknowledged
            if left > 0:
                self._acknowledged = sent.acknowledged
                self._read_timeout_handle = self._loop.call_later(left, self._on_read_timeout)
                return
        super()._on_read_timeout()

    def _holds_unsent_bytes(self) -> bool:
        if self.transport is None:
            return False
        if self.writing_paused or self.transport.get_write_buffer_size():
            return True
        # Over TLS, asyncio and uvloop do not count what waits under the encryption: the kernel's own buffer is then full.
        sent = _Sent.of(self.transport)
        return sent is not None and sent.unsent > 0

    @property
    def should_close(self) -> bool:
        # Only an upstream answering before it has read the whole request leaves bytes to send. It may never read them, and
        # the next request would wait behind them.
        return super().should_close or self._holds_unsent_bytes()

    def close(self) -> None:
        # Closed nicely, a socket stays open until the upstream reads what is left to send: maybe never.
        if self._awaits_head or self._holds_unsent_bytes():
            self.abort()
        else:
            super().close()


class _WriterByParts:
    """Writes a request body by parts, waiting for the upstream to take them: given whole, it would be encrypted and
    copied at once over TLS, and count as written."""

    def __init__(self, writer: aiohttp.abc.AbstractStreamWriter):
        self._writer = writer

    async def write(self, chunk: bytes) -> None:
        for start in range(0, len(chunk), BODY_PART_SIZE):
            await self._writer.write(chunk[start : start + BODY_PART_SIZE])


class _PayloadByParts:
    async def write_with_length(self, writer: aiohttp.abc.AbstractStreamWriter, content_length: Optional[int]) -> None:
        await super().write_with_length(_WriterByParts(writer), content_length)


class _Body(_PayloadByParts, BytesPayload):
    pass


class _StreamedBody(_PayloadByParts, AsyncIterablePayload):
    pass


class _ResponseStream(httpx.AsyncByteStream):
    def __init__(self, response: aiohttp.ClientResponse, request: httpx.Request):
        self._response = response
        self._request = request

    async def __aiter__(self) -> AsyncIterator[bytes]:
        # The read timeout bounds each wait for a chunk: aiohttp's own does not fire when its parser stalls on a
        # malformed chunk, which would hold the request and its pool slot forever.
        read_timeout = self._request.extensions.get("timeout", {}).get("read")
        chunks = self._response.content.iter_any().__aiter__()
        try:
            while True:
                try:
                    async with asyncio.timeout(read_timeout):
                        chunk = await anext(chunks)
                except StopAsyncIteration:
                    return
                yield chunk
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            raise _translate(exc, self._request) from exc

    async def aclose(self) -> None:
        self._response.release()


HTTPX_ONLY_ARGUMENTS = ("cert", "proxy", "uds", "local_address", "socket_options", "trust_env")

_WAY_OUT = " Set `http_client.transport.type: httpx.AsyncHTTPTransport` to keep httpx's transport."


_UNSUPPORTED_AIOHTTP = (
    f"aiohttp {aiohttp.__version__} does not let HARP make its connections, so nothing would bound some of the waits for "
    "an upstream: install a version HARP supports." + _WAY_OUT
)


def _check_connector() -> None:
    """Fails at startup if aiohttp dropped the private attribute that sets the class of its connections."""
    loop = asyncio.SelectorEventLoop()  # never run: a connector wants one, and the session's is not known yet
    try:
        if not hasattr(aiohttp.BaseConnector(loop=loop), "_factory"):
            raise RuntimeError(_UNSUPPORTED_AIOHTTP)
    finally:
        loop.close()


def _trusted_certificates() -> ssl.SSLContext:
    """What httpx trusts for `verify: true`: `SSL_CERT_FILE`, else `SSL_CERT_DIR`, else certifi."""
    if cafile := os.environ.get("SSL_CERT_FILE"):
        try:
            return ssl.create_default_context(cafile=cafile)
        except OSError as exc:  # httpx fails the same way, at startup
            raise ValueError(f"SSL_CERT_FILE is set to {cafile!r}, which cannot be read as a CA bundle: {exc}") from exc
    if capath := os.environ.get("SSL_CERT_DIR"):
        if os.path.isdir(capath):
            return ssl.create_default_context(capath=capath)
    return ssl.create_default_context(cafile=certifi.where())


class AiohttpTransport(httpx.AsyncBaseTransport):
    """
    An httpx transport sending requests with aiohttp instead of httpcore: the httpx Request/Response contract stays,
    so hishel and the filters keep working on top.

    Bodies reach the wire and come back untouched: no header added, no redirect followed, no content decoding (httpx
    decodes when the content is read, as with its own transport).
    """

    def __init__(
        self,
        *,
        verify: Union[bool, ssl.SSLContext] = True,
        retries: int = 0,
        limits: httpx.Limits = DEFAULT_LIMITS,
        http1: bool = True,
        http2: bool = False,
        **httpx_only,
    ):
        # What aiohttp cannot honour is refused here, never ignored.
        if retries:
            raise ValueError("The aiohttp transport cannot honour `retries`: aiohttp does not retry." + _WAY_OUT)
        if not isinstance(verify, (bool, ssl.SSLContext)):
            raise ValueError(
                "The aiohttp transport cannot honour this `verify`: give a boolean or an SSLContext." + _WAY_OUT
            )
        if limits.max_keepalive_connections is not None:
            raise ValueError(
                "The aiohttp transport cannot honour `max_keepalive_connections`: aiohttp has no such limit." + _WAY_OUT
            )
        if http2:
            raise ValueError("The aiohttp transport cannot honour `http2`: aiohttp speaks HTTP/1.1 only." + _WAY_OUT)
        if not http1:
            raise ValueError("The aiohttp transport cannot honour `http1: false`: it speaks HTTP/1.1 only." + _WAY_OUT)
        for name in httpx_only:
            if name in HTTPX_ONLY_ARGUMENTS:
                raise ValueError(f"The aiohttp transport cannot honour `{name}`: it is an httpx setting." + _WAY_OUT)
        if httpx_only:
            raise TypeError(f"Unexpected arguments: {', '.join(httpx_only)}.")
        if verify is True:
            verify = _trusted_certificates()
        self._verify = verify
        self._limits = limits
        self._session: Optional[aiohttp.ClientSession] = None
        self._makes_connections = False
        _check_connector()

    def _make_connection(self) -> _Protocol:
        self._makes_connections = True
        return _Protocol(loop=asyncio.get_running_loop())

    def _get_session(self) -> aiohttp.ClientSession:
        # Created on first use: it must belong to the running loop, which the service container does not know.
        if self._session is None:
            connector = aiohttp.TCPConnector(
                limit=self._limits.max_connections or 0,
                keepalive_timeout=self._limits.keepalive_expiry or 0,
                ssl=self._verify if isinstance(self._verify, ssl.SSLContext) else (None if self._verify else False),
            )
            # aiohttp gives no other way to choose the class of its connections.
            connector._factory = self._make_connection
            session = aiohttp.ClientSession(
                connector=connector,
                cookie_jar=aiohttp.DummyCookieJar(),
                auto_decompress=False,
                max_line_size=MAX_LINE_SIZE,
                max_field_size=MAX_FIELD_SIZE,
                max_headers=MAX_HEADERS,
                skip_auto_headers=(hdrs.ACCEPT, hdrs.ACCEPT_ENCODING, hdrs.USER_AGENT, hdrs.CONTENT_TYPE),
            )
            # aiohttp's own merge keeps one of the headers repeated in different casings (`X-A`, `x-a`): hand them over
            # as given. Set on the instance, as subclassing a session is discouraged by aiohttp.
            session._prepare_headers = lambda headers: CIMultiDict(headers or ())
            self._session = session
        return self._session

    @staticmethod
    def _timeout(request: httpx.Request) -> aiohttp.ClientTimeout:
        timeout = request.extensions.get("timeout", {})
        return aiohttp.ClientTimeout(
            total=None,
            connect=timeout.get("pool"),
            sock_connect=timeout.get("connect"),
            sock_read=timeout.get("read"),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        chunked = "transfer-encoding" in request.headers
        body = _StreamedBody(request.stream) if chunked else _Body(await request.aread())
        # Built by hand: aiohttp merges what it is given as a list or a dict, and duplicates in other casings are lost.
        content_lengths = {value for name, value in request.headers.raw if name.lower() == b"content-length"}
        if len(content_lengths) > 1:
            raise httpx.LocalProtocolError("Several distinct Content-Length values.", request=request)
        headers = CIMultiDict()
        # `Expect` would make aiohttp wait for a `100 Continue` that may never come, and no timeout bounds that wait.
        # It sets `Transfer-Encoding` itself when asked to chunk.
        left_out = {b"expect", b"transfer-encoding"} if chunked else {b"expect"}
        for name, value in request.headers.raw:
            if name.lower() not in left_out:
                headers.add(name.decode(HEADER_ENCODING), value.decode(HEADER_ENCODING))
        try:
            response = await self._get_session().request(
                request.method,
                # Already encoded as received: yarl would decode `%3B`, `%2e`... and the upstream would see another path.
                # Without its userinfo: aiohttp refuses a url carrying credentials next to an Authorization header, and
                # httpx already put them in the header (a client replaces an Authorization already on the request).
                yarl.URL(str(request.url), encoded=True).with_user(None),
                data=body if body.size != 0 else None,
                headers=headers,
                chunked=chunked or None,
                allow_redirects=False,
                timeout=self._timeout(request),
            )
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            raise _translate(exc, request) from exc
        finally:
            # Read above into the request: the response stream keeps the request, and must not keep its body.
            release_body(request)

        if not self._makes_connections:
            response.close()
            raise RuntimeError(_UNSUPPORTED_AIOHTTP)

        return httpx.Response(
            response.status,
            headers=list(response.raw_headers),
            stream=_ResponseStream(response, request),
            extensions={"reason_phrase": (response.reason or "").encode(), "http_version": b"HTTP/1.1"},
        )

    async def aclose(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None
