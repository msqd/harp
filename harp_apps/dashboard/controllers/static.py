import asyncio
import hashlib
import mimetypes
import os
import re
from email.utils import formatdate
from pathlib import Path
from typing import BinaryIO, Iterable, Iterator, NamedTuple
from urllib.parse import unquote

from asgiref.typing import ASGISendCallable

from harp import get_logger
from harp.asgi.bridge.responses import MAX_SEND_SLICE
from harp.http import HttpRequest

logger = get_logger(__name__)

#: The names the frontend build gives to what it bundles: their content never changes under the same name.
HASHED_ASSET = re.compile(r"assets/.+-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+")

#: The quoted part of an entity tag: comparing it alone is the weak comparison If-None-Match asks for.
OPAQUE_TAG = re.compile(r'"[^"]*"')

#: The encodings the build writes next to a file, the preferred one first.
SIBLING_SUFFIXES = {"br": ".br", "gzip": ".gz"}

#: Longer than any file or route of the dashboard. Resolving a path costs the square of its number of segments, so a
#: longer one is not looked up at all.
MAX_PATH_LENGTH = 1024

QVALUE = re.compile(r"0(\.[0-9]{0,3})?|1(\.0{0,3})?")


def _weights(accept_encoding: str) -> dict[str, float]:
    """The weight an ``Accept-Encoding`` header gives to each coding it names. An invalid weight refuses the coding."""
    weights = {}
    for item in accept_encoding.lower().split(","):
        coding, *params = item.split(";")
        weight = 1.0
        for param in params:
            name, _, value = param.partition("=")
            if name.strip() == "q":
                weight = float(value) if QVALUE.fullmatch(value.strip()) else 0.0
        weights[coding.strip()] = weight
    return weights


def _resolve_in(root: Path, relative) -> Path | None:
    """Where ``relative`` leads from ``root``, symbolic links followed, or ``None`` if that is outside of ``root``."""
    path = Path(os.path.realpath(root / relative))
    return path if path.is_relative_to(root) else None


def _file_in(root: Path, relative) -> Path | None:
    path = _resolve_in(root, relative)
    # os.path.isfile, unlike Path.is_file, is false for a name the filesystem cannot hold
    return path if path and os.path.isfile(path) else None


def _negotiate(root: Path, file: Path, accept_encoding: str) -> Iterator[tuple[Path, str | None]]:
    """What may be sent for ``file``, with its content coding, the best first: the compressed siblings the client
    accepts, then the identity file, which is left even to a client refusing it."""
    weights = _weights(accept_encoding)
    accepted = {coding: weights.get(coding, weights.get("*", 0)) for coding in SIBLING_SUFFIXES}
    # a stable sort: at equal weight, the preferred coding stays first
    for coding in sorted(accepted, key=accepted.get, reverse=True):
        if not accepted[coding] or accepted[coding] < weights.get("identity", 0):
            break
        if sibling := _file_in(root, file.with_name(file.name + SIBLING_SUFFIXES[coding])):
            yield sibling, coding
    yield file, None


def _no_follow(path: str, flags: int) -> int:
    # the path is resolved: a link found there now was put after the check, and is not followed (no such flag on Windows)
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0))


class _Opened(NamedTuple):
    """A file open for reading, and what was read of it to describe it."""

    handle: BinaryIO
    coding: str | None
    etag: str
    length: int
    modified: float


def _open_first(candidates: Iterable[tuple[Path, str | None]]) -> _Opened | None:
    """The first candidate that can be read, if any. It is hashed in blocks, never held whole, and described from the
    handle that will send it: a file replaced meanwhile changes nothing."""
    for path, coding in candidates:
        try:
            handle = open(path, "rb", opener=_no_follow)
        except OSError:
            continue
        try:
            # from the content, not the modification time: two releases can ship equal timestamps and sizes
            etag = f'"{hashlib.file_digest(handle, "sha256").hexdigest()[:32]}"'
            return _Opened(handle, coding, etag, handle.tell(), os.fstat(handle.fileno()).st_mtime)
        except OSError:
            handle.close()
    return None


def _plain(status: int, message: str, headers: dict | None = None) -> tuple[int, dict, bytes]:
    body = message.encode()
    return (
        status,
        {**(headers or {}), "Content-Type": "text/plain; charset=utf-8", "Content-Length": str(len(body))},
        body,
    )


async def _send_file(handle: BinaryIO, length: int, asgi_send: ASGISendCallable):
    """Sends ``length`` bytes of an open file, one block at a time, each read once the previous one is taken."""
    while True:
        try:
            block = await asyncio.to_thread(handle.read, min(length, MAX_SEND_SLICE))
        except OSError:
            block = b""
        if length and not block:
            # truncated since it was hashed, or unreadable: left without its last message, so that the server closes
            # the connection
            logger.warning("Static file not read to its end during its transfer.", path=handle.name)
            return
        length -= len(block)
        more_body = length > 0
        await asgi_send({"type": "http.response.body", "body": block, "more_body": more_body})
        if not more_body:
            return


def _close(body: bytes | BinaryIO):
    if not isinstance(body, bytes):
        body.close()


class StaticFiles:
    """Serves the files of one or more frontend builds, each under its URL prefix. A path without a dot is a route of
    the application: it gets the ``index.html`` of its build."""

    def __init__(self, roots: dict):
        """``roots`` maps a URL prefix (``/``, ``/next``) to the directory of the build served under it."""
        # longest prefix first: "/next" wins over "/"
        self._roots = sorted(
            ((prefix.rstrip("/"), Path(root).resolve()) for prefix, root in roots.items()),
            key=lambda item: len(item[0]),
            reverse=True,
        )

    async def __call__(self, request: HttpRequest, asgi_send: ASGISendCallable):
        if_none_match = ",".join(request.headers.getall("if-none-match", []))
        accept_encoding = ",".join(request.headers.getall("accept-encoding", []))
        responding = asyncio.ensure_future(
            asyncio.to_thread(self._respond, request.method, request.path, if_none_match, accept_encoding)
        )
        try:
            status, headers, body = await asyncio.shield(responding)
        except asyncio.CancelledError:
            # the thread goes on, and may still open a file
            responding.add_done_callback(lambda done: done.exception() or _close(done.result()[2]))
            raise
        try:
            await asgi_send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
                }
            )
            if isinstance(body, bytes):
                await asgi_send({"type": "http.response.body", "body": b"" if request.method == "HEAD" else body})
            else:
                await _send_file(body, int(headers["Content-Length"]), asgi_send)
        finally:
            _close(body)

    def _respond(
        self, method: str, path: str, if_none_match: str, accept_encoding: str
    ) -> tuple[int, dict, bytes | BinaryIO]:
        """The response to send. Its body is the open file when it is one to transfer."""
        if method not in ("GET", "HEAD"):
            return _plain(405, "Method not allowed.", {"Allow": "GET, HEAD"})
        if not (found := self._find(path)):
            return _plain(404, "Not found.")
        root, file = found

        if not (opened := _open_first(_negotiate(root, file, accept_encoding))):
            return _plain(404, "Not found.")
        handle, coding, etag, length, modified = opened

        hashed = HASHED_ASSET.fullmatch(file.relative_to(root).as_posix())
        headers = {
            "Cache-Control": "public, max-age=31536000, immutable" if hashed else "no-cache",
            "ETag": etag,
            "Last-Modified": formatdate(modified, usegmt=True),
            "Vary": "Accept-Encoding",
        }
        if if_none_match.strip() == "*" or etag in OPAQUE_TAG.findall(if_none_match):
            handle.close()
            return 304, headers, b""

        headers["Content-Type"] = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        headers["Content-Length"] = str(length)
        if coding:
            headers["Content-Encoding"] = coding
        if method == "HEAD":
            handle.close()
            return 200, headers, b""
        handle.seek(0)
        return 200, headers, handle

    def _find(self, path: str) -> tuple[Path, Path] | None:
        """The build a request path belongs to and the file it gets there, if any."""
        try:
            # the path is as received, percent encoded: decode once, then check what it really names
            path = unquote(path, errors="strict")
        except UnicodeDecodeError:
            return None
        if len(path) > MAX_PATH_LENGTH or "\0" in path or "\\" in path:
            return None

        for prefix, root in self._roots:
            if path == prefix or path.startswith(prefix + "/"):
                break
        else:
            return None

        relative = path[len(prefix) + 1 :]
        # absolute or climbing: refused as named, even when it would lead back into the build
        if relative.startswith("/") or ".." in relative.split("/"):
            return None
        file = _file_in(root, relative if "." in relative else "index.html")
        # a compressed sibling is an encoding of another file, not a file of its own
        if not file or file.suffix in SIBLING_SUFFIXES.values():
            return None
        return root, file
