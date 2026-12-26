import asyncio
import hashlib
import mimetypes
import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from email.utils import formatdate
from pathlib import Path
from typing import BinaryIO, Iterator, NamedTuple
from urllib.parse import unquote

from asgiref.typing import ASGIReceiveCallable, ASGISendCallable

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

#: How many hashes of files are remembered, the oldest one forgotten first: several times the files of a build.
MAX_ETAGS = 1024

QVALUE = re.compile(r"0(\.[0-9]{0,3})?|1(\.0{0,3})?")

# Files are only opened in this thread, each time for one hash or one block: however many requests wait for it, one file
# is open, one hash is computed, and the default executor is left to the proxy.
_READER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="harp-dashboard-static")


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


def _file_in(root: Path, relative) -> Path | None:
    """The file ``relative`` leads to from ``root``, symbolic links followed, or ``None`` if there is none or it is
    outside of ``root``."""
    path = Path(os.path.realpath(root / relative))
    # os.path.isfile, unlike Path.is_file, is false for a name the filesystem cannot hold
    return path if path.is_relative_to(root) and os.path.isfile(path) else None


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


class _File(NamedTuple):
    """A version of a file: another file put in its place, or the same one once written to, is not equal to it."""

    path: Path
    device: int
    inode: int
    size: int
    modified_ns: int
    changed_ns: int  # unlike the modification time, no program sets it back

    @classmethod
    def of(cls, path: Path, handle: BinaryIO) -> "_File":
        stat = os.fstat(handle.fileno())
        return cls(path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def _read_block(file: _File, offset: int) -> bytes | None:
    """One block of a file, or ``None`` if it cannot be read or is not the same version any more."""
    with suppress(OSError), open(file.path, "rb", opener=_no_follow) as handle:
        handle.seek(offset)
        block = handle.read(MAX_SEND_SLICE)
        # once read: a change made meanwhile is seen too
        if _File.of(file.path, handle) == file:
            return block
    return None


def _plain(status: int, message: str, headers: dict | None = None) -> tuple[int, dict, bytes]:
    body = message.encode()
    return (
        status,
        {**(headers or {}), "Content-Type": "text/plain; charset=utf-8", "Content-Length": str(len(body))},
        body,
    )


class _ClientGone(Exception):
    """The client left before the end of its response."""


async def _disconnected(asgi_receive: ASGIReceiveCallable):
    while (await asgi_receive())["type"] != "http.disconnect":
        pass


async def _read(client_gone: asyncio.Future, function, *args):
    """Calls ``function`` in the reading thread. Raises :class:`_ClientGone` as soon as the client leaves: the server
    does not cancel its request. A call still waiting for the thread is then dropped."""
    if not client_gone.done():
        call = asyncio.get_running_loop().run_in_executor(_READER, function, *args)
        try:
            await asyncio.wait({call, client_gone}, return_when=asyncio.FIRST_COMPLETED)
            if call.done():
                return call.result()
        finally:
            call.cancel()
    raise _ClientGone()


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
        self._etags: dict[_File, str] = {}

    def covers(self, path: str) -> bool:
        """Whether a request path, percent encoded, is under the prefix of one of the builds."""
        return self._build_of(unquote(path)) is not None

    async def __call__(self, request: HttpRequest, asgi_send: ASGISendCallable, asgi_receive: ASGIReceiveCallable):
        client_gone = asyncio.ensure_future(_disconnected(asgi_receive))
        try:
            await self._serve(request, asgi_send, client_gone)
        except _ClientGone:
            pass
        finally:
            client_gone.cancel()

    async def _serve(self, request: HttpRequest, asgi_send: ASGISendCallable, client_gone: asyncio.Future):
        if_none_match = ",".join(request.headers.getall("if-none-match", []))
        accept_encoding = ",".join(request.headers.getall("accept-encoding", []))
        status, headers, body = await _read(
            client_gone, self._respond, request.method, request.path, if_none_match, accept_encoding
        )
        await asgi_send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
            }
        )
        if isinstance(body, bytes):
            await asgi_send({"type": "http.response.body", "body": b"" if request.method == "HEAD" else body})
            return
        # at least one round: an empty file still sends its last message
        for offset in range(0, max(body.size, 1), MAX_SEND_SLICE):
            block = await _read(client_gone, _read_block, body, offset)
            if block is None:
                # left without its last message, so that the server closes the connection
                logger.warning("Static file changed or unreadable during its transfer.", path=str(body.path))
                return
            more_body = offset + MAX_SEND_SLICE < body.size
            await asgi_send({"type": "http.response.body", "body": block, "more_body": more_body})

    def _respond(
        self, method: str, path: str, if_none_match: str, accept_encoding: str
    ) -> tuple[int, dict, bytes | _File]:
        """The response to send. Its body is the file when it is one to transfer."""
        if method not in ("GET", "HEAD"):
            return _plain(405, "Method not allowed.", {"Allow": "GET, HEAD"})
        if not (found := self._find(path)):
            return _plain(404, "Not found.")
        root, path = found

        # the first candidate that can be read
        for candidate, coding in _negotiate(root, path, accept_encoding):
            with suppress(OSError):
                file, etag = self._describe(candidate)
                break
        else:
            return _plain(404, "Not found.")

        hashed = HASHED_ASSET.fullmatch(path.relative_to(root).as_posix())
        headers = {
            "Cache-Control": "public, max-age=31536000, immutable" if hashed else "no-cache",
            "ETag": etag,
            "Last-Modified": formatdate(file.modified_ns / 1e9, usegmt=True),
            "Vary": "Accept-Encoding",
        }
        if if_none_match.strip() == "*" or etag in OPAQUE_TAG.findall(if_none_match):
            return 304, headers, b""

        headers["Content-Type"] = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        headers["Content-Length"] = str(file.size)
        if coding:
            headers["Content-Encoding"] = coding
        return 200, headers, b"" if method == "HEAD" else file

    def _describe(self, path: Path) -> tuple[_File, str]:
        """The current version of a file and its entity tag, hashed in blocks once per version."""
        with open(path, "rb", opener=_no_follow) as handle:
            # taken before the hash: if the file changes meanwhile, it is not of this version any more, and not sent
            file = _File.of(path, handle)
            if file not in self._etags:
                # from the content, not the modification time: two releases can ship equal timestamps and sizes
                etag = f'"{hashlib.file_digest(handle, "sha256").hexdigest()[:32]}"'
                if len(self._etags) >= MAX_ETAGS:
                    del self._etags[next(iter(self._etags))]
                self._etags[file] = etag
        return file, self._etags[file]

    def _build_of(self, path: str) -> tuple[str, Path] | None:
        """The prefix and the directory of the build a decoded path belongs to."""
        for prefix, root in self._roots:
            if path == prefix or path.startswith(prefix + "/"):
                return prefix, root
        return None

    def _find(self, path: str) -> tuple[Path, Path] | None:
        """The build a request path belongs to and the file it gets there, if any."""
        try:
            # the path is as received, percent encoded: decode once, then check what it really names
            path = unquote(path, errors="strict")
        except UnicodeDecodeError:
            return None
        if len(path) > MAX_PATH_LENGTH or "\0" in path or "\\" in path:
            return None

        if not (build := self._build_of(path)):
            return None
        prefix, root = build
        relative = path[len(prefix) + 1 :]
        # absolute or climbing: refused as named, even when it would lead back into the build
        if relative.startswith("/") or ".." in relative.split("/"):
            return None
        file = _file_in(root, relative if "." in relative else "index.html")
        # a compressed sibling is an encoding of another file, not a file of its own
        if not file or file.suffix in SIBLING_SUFFIXES.values():
            return None
        return root, file
