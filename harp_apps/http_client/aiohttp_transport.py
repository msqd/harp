import asyncio
import os
import ssl
from typing import AsyncIterator, Optional, Union

import aiohttp
import certifi
import httpx
import yarl
from aiohttp import hdrs
from multidict import CIMultiDict

from harp.utils.bytes import HEADER_ENCODING
from .bodies import release_body

# What httpx's default transport allows.
DEFAULT_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=None, keepalive_expiry=5.0)


#: What aiohttp's parser accepts of a response head. Its defaults (8190 bytes a line or field, 128 headers) refuse
#: responses httpx takes. The product bounds the memory a hostile upstream can make one response hold (about 4 MiB).
MAX_LINE_SIZE = MAX_FIELD_SIZE = 16384
MAX_HEADERS = 256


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

    def _get_session(self) -> aiohttp.ClientSession:
        # Created on first use: it must belong to the running loop, which the service container does not know.
        if self._session is None:
            session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(
                    limit=self._limits.max_connections or 0,
                    keepalive_timeout=self._limits.keepalive_expiry or 0,
                    ssl=self._verify if isinstance(self._verify, ssl.SSLContext) else (None if self._verify else False),
                ),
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
        body = request.stream if chunked else await request.aread()
        # Built by hand: aiohttp merges what it is given as a list or a dict, and duplicates in other casings are lost.
        content_lengths = {value for name, value in request.headers.raw if name.lower() == b"content-length"}
        if len(content_lengths) > 1:
            raise httpx.LocalProtocolError("Several distinct Content-Length values.", request=request)
        headers = CIMultiDict()
        for name, value in request.headers.raw:
            if not (chunked and name.lower() == b"transfer-encoding"):  # aiohttp sets it when asked to chunk
                headers.add(name.decode(HEADER_ENCODING), value.decode(HEADER_ENCODING))
        try:
            response = await self._get_session().request(
                request.method,
                # Already encoded as received: yarl would decode `%3B`, `%2e`... and the upstream would see another path.
                # Without its userinfo: aiohttp refuses a url carrying credentials next to an Authorization header, and
                # httpx already put them in the header (a client replaces an Authorization already on the request).
                yarl.URL(str(request.url), encoded=True).with_user(None),
                data=body or None,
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
