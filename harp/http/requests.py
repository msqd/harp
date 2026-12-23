import binascii
from base64 import b64decode
from typing import Optional

from httpx import AsyncByteStream, ByteStream
from multidict import CIMultiDict, MultiDict, getversion

from .bridges import HttpRequestStubBridge
from .errors import ClientDisconnected
from .typing import BaseHttpMessage, HttpRequestBridge
from .utils.cookies import parse_cookie


class HttpRequest(BaseHttpMessage):
    kind = "request"

    def __init__(
        self,
        impl: Optional[HttpRequestBridge] = None,
        *,
        extensions: Optional[dict] = None,
        **kwargs,
    ):
        super().__init__(extensions=extensions)

        if impl is None:
            impl = HttpRequestStubBridge(**kwargs)
        else:
            if len(kwargs) > 0:
                raise ValueError("Cannot pass both an implementation and non-explicit keyword arguments.")

        self._impl = impl

        # Initialize properties from the implementation bridge
        self.method = self._impl.get_method()
        self.path = self._impl.get_path()
        self._query = self._impl.get_query()
        self._raw_query = self._impl.get_raw_query()
        #: Changes on every write to the query, one that leaves the values as they were included.
        self._received_query_version = getversion(self._query)
        self.server_ipaddr = self._impl.get_server_ipaddr()
        self.server_port = self._impl.get_server_port()
        self.client_ipaddr = self._impl.get_client_ipaddr()
        self._headers = self._impl.get_headers()
        self._stream = self._impl.get_stream()
        #: The headers as the client sent them, set once the proxy took the request in: rules edit ``headers`` in
        #: place afterwards, and the recording keeps these.
        self.received_headers: Optional[CIMultiDict] = None

    @property
    def query(self) -> MultiDict:
        return self._query

    @query.setter
    def query(self, query):
        self._query = query
        self._raw_query = None

    @property
    def raw_query(self) -> Optional[bytes]:
        """The query string as received, as long as nothing was written to :attr:`query`; ``None`` afterwards."""
        if self._raw_query is None or getversion(self._query) != self._received_query_version:
            return None
        return self._raw_query

    @property
    def stream(self):
        return self._stream

    @stream.setter
    def stream(self, stream: AsyncByteStream):
        self._stream = stream
        if hasattr(self, "_body"):
            delattr(self, "_body")

    @property
    def headers(self) -> CIMultiDict:
        return self._headers

    @headers.setter
    def headers(self, headers):
        self._headers = CIMultiDict(headers)

    @property
    def cookies(self) -> dict:
        cookies = {}
        for header in self.headers.getall("cookie", []):
            cookies.update(parse_cookie(header))
        return cookies

    @property
    def basic_auth(self) -> tuple[str, str] | None:
        """Parse and returns basic auth from headers."""
        for header in self.headers.getall("authorization", []):
            try:
                _type, _auth = header.split(" ", 1)
            except ValueError:
                continue

            if _type.lower() == "basic":
                try:
                    user, passwd = b64decode(_auth).decode("utf-8").split(":", 1)
                except (binascii.Error, ValueError):
                    continue

                return user, passwd

    @property
    def body(self) -> bytes:
        """Returns the previously read body of the request. Raises a RuntimeError if the body has not been read yet,
        you must await the `read()` asynchronous method first, which cannot be done here because properties are
        synchronous, so we let the user explicitely call it before."""
        if not hasattr(self, "_body"):
            raise RuntimeError("Request body has not been read yet, please await `read()` first.")
        return self._body

    async def aread(self) -> bytes:
        """Read all chunks from request. We may want to be able to read partial body later, but for now it's all or
        nothing. This method does nothing if the body has already been read. When the client left before the end, the
        partial body is available as ``body`` and :class:`ClientDisconnected` is raised on every call."""
        if getattr(self, "_disconnected", False):
            raise ClientDisconnected("Client disconnected before the end of the request body.")
        if not hasattr(self, "_body"):
            parts = []
            try:
                async for part in self._stream:
                    parts.append(part)
            except ClientDisconnected:
                # Keep what arrived, so it can still be recorded, but never present it as the whole body.
                self._body = b"".join(parts)
                self._stream = ByteStream(self._body)
                self._disconnected = True
                raise
            self._body = b"".join(parts)
            # self.headers["content-length"] = str(len(self.body))
        if not isinstance(self._stream, ByteStream):
            self._stream = ByteStream(self._body)
        return self.body

    def __str__(self):
        return f"{self.method} {self.path}"


class ForwardedHttpRequest(BaseHttpMessage):
    """What HARP sent upstream for a request: its method, target and headers. The body is not recorded."""

    kind = "forwarded-request"

    def __init__(self, *, method: str, path: str, query, headers):
        super().__init__()
        self.method = method
        self.path = path
        self.query = MultiDict(query)
        self._headers = CIMultiDict(headers)

    @property
    def headers(self) -> CIMultiDict:
        return self._headers

    @property
    def body(self) -> bytes:
        return b""
