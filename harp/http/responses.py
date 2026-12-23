import json
from httpx import AsyncByteStream, ByteStream, codes
from multidict import CIMultiDict, CIMultiDictProxy
from typing import Optional

from harp.utils.bytes import ensure_bytes, header_str
from .typing import BaseHttpMessage


_MISSING = object()


class _JoinedLines:
    """Reads a multidict as one entry per name, the lines of a repeated one joined with ``", "``."""

    def multi_items(self) -> list[tuple[str, str]]:
        """The header lines, one pair each, in order."""
        return list(CIMultiDict(self).items())  # a plain copy: it keeps the lines, and reads them as such

    def __getitem__(self, name):
        return self._join(self.getall(name))

    def get(self, name, default=None):
        return self[name] if name in self else default

    def getone(self, name, default=_MISSING):
        return self[name] if default is _MISSING else self.get(name, default)

    def items(self):
        return self._joined().items()

    def values(self):
        return self._joined().values()

    def keys(self):
        return self._joined().keys()

    def __iter__(self):
        return iter(self.keys())

    def __len__(self):
        return len(self._joined())

    def _joined(self) -> CIMultiDict:
        lines = {}
        for name, value in self.multi_items():
            lines.setdefault(name.lower(), (name, []))[1].append(value)
        return CIMultiDict((name, self._join(values)) for name, values in lines.values())

    @staticmethod
    def _join(lines):
        return lines[0] if len(lines) == 1 else ", ".join(map(header_str, lines))


class ResponseHeaders(_JoinedLines, CIMultiDict):
    """Response headers, where a name sent on several lines reads as one text, its lines joined with ``", "``.

    Reading, looping, removing and assigning act on whole names. Only ``getall``, ``popall``, ``add`` and
    ``multi_items`` know about the lines.
    """

    def pop(self, name, default=_MISSING):
        if default is not _MISSING and name not in self:
            return default
        return self._join(self.popall(name))

    popone = pop

    def popitem(self):
        name, value = super().popitem()
        return name, self._join([*self.popall(name, []), value])

    def setdefault(self, name, default=None):
        super().setdefault(name, default)
        return self[name]

    def __reduce__(self):
        return type(self), (self.multi_items(),)


class ReadOnlyResponseHeaders(_JoinedLines, CIMultiDictProxy):
    """The headers of a response already sent: they read as :class:`ResponseHeaders`, and cannot change."""


class HttpResponse(BaseHttpMessage):
    kind = "response"

    def __init__(
        self,
        body: bytes | str,
        /,
        *,
        status: int = 200,
        headers: Optional[dict] = None,
        content_type=None,
        extensions: Optional[dict] = None,
    ):
        super().__init__(extensions=extensions)

        self._body = ensure_bytes(body)
        self._status = int(status)
        self._headers = ResponseHeaders(headers or {})
        self._stream: AsyncByteStream = ByteStream(self._body)

        if content_type:
            self._headers["content-type"] = content_type

    @property
    def stream(self):
        return self._stream

    @stream.setter
    def stream(self, stream):
        self._stream = stream
        if hasattr(self, "_body"):
            delattr(self, "_body")

    @property
    def body(self) -> bytes:
        if not hasattr(self, "_body"):
            raise RuntimeError("The 'body' attribute is not available, please await `aread()` first.")
        return self._body

    @property
    def status(self) -> int:
        return self._status

    @property
    def reason_phrase(self) -> str:
        try:
            reason_phrase = self.extensions["reason_phrase"]
        except KeyError:
            return codes.get_reason_phrase(self.status)

        if isinstance(reason_phrase, bytes):
            return reason_phrase.decode("ascii", errors="ignore")
        return reason_phrase

    @property
    def headers(self) -> ResponseHeaders:
        return self._headers

    @headers.setter
    def headers(self, headers: CIMultiDict):
        self._headers = ResponseHeaders(headers)

    @property
    def content_type(self) -> str:
        return self._headers.get("content-type", "text/plain")

    async def aread(self):
        if not hasattr(self, "_body"):
            self._body = b"".join([part async for part in self._stream])
        if not isinstance(self._stream, ByteStream):
            self._stream = ByteStream(self._body)
        return self.body


class JsonHttpResponse(HttpResponse):
    def __init__(self, body: dict, /, *, status: int = 200, headers: dict = None):
        from harp.views.json import serialize

        super().__init__(
            serialize(body),
            status=status,
            headers=headers,
            content_type="application/json",
        )

    def asdict(self):
        return json.loads(self.body)


class AlreadyHandledHttpResponse(HttpResponse):
    def __init__(self):
        super().__init__(b"")


class RedirectHttpResponse(HttpResponse):
    def __init__(self, location: str, /, *, status: int = 302, headers: dict = None):
        super().__init__(b"", status=status, headers={**(headers or {}), "Location": location})
