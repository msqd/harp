import asyncio
import io
import os
import re
import threading
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from multidict import CIMultiDict

from harp.asgi.bridge.responses import SendTimedOut, timed_send
from harp.http import HttpRequest
from harp_apps.dashboard.controllers import static as static_module
from harp_apps.dashboard.controllers.static import StaticFiles

INDEX = b"<!DOCTYPE html><title>HARP</title>"
SCRIPT = b"console.log('HARP')\n" * 100
HASHED = "/assets/index-Cp_P-mlM.js"
GZIPPED = b"the gzipped script"
BROTLI = b"the brotli script"


@pytest.fixture
def build(tmp_path):
    root = tmp_path / "web"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_bytes(INDEX)
    (root / "assets" / "index-Cp_P-mlM.js").write_bytes(SCRIPT)
    (root / "favicon.ico").write_bytes(b"icon")
    return root


class Mounted:
    """The files of a build, served as the dashboard does: at the root, or under a prefix beside another build. The
    paths asked for are the ones inside the build."""

    def __init__(self, build, prefix):
        other = build.parent / "other"
        other.mkdir(exist_ok=True)
        (other / "index.html").write_bytes(b"the index of the other build")
        self.prefix = prefix
        self.files = StaticFiles({"/": other, "/next": other} | {prefix or "/": build})

    async def __call__(self, request, asgi_send, asgi_receive):
        path = self.prefix + request.path
        await self.files(
            HttpRequest(method=request.method, path=path, headers=request.headers), asgi_send, asgi_receive
        )


@pytest.fixture(params=["", "/next"], ids=["at-root", "at-next"])
def prefix(request):
    return request.param


@pytest.fixture
def static(build, prefix):
    return Mounted(build, prefix)


class Response:
    def __init__(self, messages):
        start, *bodies = messages
        self.status = start["status"]
        self.headers = CIMultiDict((name.decode(), value.decode()) for name, value in start["headers"])
        self.body = b"".join(message.get("body", b"") for message in bodies)


async def connected():
    """The ASGI receive of a client that stays."""
    await asyncio.Event().wait()


async def request(static, path, *, method="GET", headers=None):
    messages = []

    async def asgi_send(message):
        messages.append(message)

    await static(HttpRequest(method=method, path=path, headers=headers or {}), asgi_send, connected)
    return Response(messages)


async def test_a_hashed_asset_is_cached_forever(static):
    response = await request(static, HASHED)

    assert response.status == 200
    assert response.body == SCRIPT
    assert response.headers["content-type"] == "text/javascript"
    assert response.headers["content-length"] == str(len(SCRIPT))
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


@pytest.mark.parametrize("path", ["/", "/index.html", "/transactions", "/transactions/2HxyZ"])
async def test_index_and_application_routes_are_revalidated(static, path):
    response = await request(static, path)

    assert response.status == 200
    assert response.body == INDEX
    assert response.headers["content-type"] == "text/html"
    assert response.headers["cache-control"] == "no-cache"


async def test_a_file_without_a_hash_is_revalidated(static):
    response = await request(static, "/favicon.ico")

    assert response.body == b"icon"
    assert response.headers["cache-control"] == "no-cache"


async def test_one_instance_serves_two_builds(build, tmp_path):
    next_build = tmp_path / "next"
    (next_build / "assets").mkdir(parents=True)
    (next_build / "index.html").write_bytes(b"next index")
    (next_build / "assets" / "main-a1B2c3D4.js").write_bytes(b"next script")
    static = StaticFiles({"/": build, "/next": next_build})

    for path in ("/next", "/next/", "/next/transactions"):
        assert (await request(static, path)).body == b"next index"
    script = await request(static, "/next/assets/main-a1B2c3D4.js")
    assert script.body == b"next script"
    assert "immutable" in script.headers["cache-control"]
    assert (await request(static, "/nextgen")).body == INDEX
    assert (await request(static, "/")).body == INDEX
    assert (await request(static, HASHED)).body == SCRIPT
    assert (await request(static, "/next" + HASHED)).status == 404


async def test_the_etag_is_strong_and_follows_the_content_not_the_timestamp(static, build):
    index = build / "index.html"
    first = await request(static, "/")
    stat = index.stat()
    while index.stat().st_ctime_ns == stat.st_ctime_ns:  # the clock of the filesystem ticks every few milliseconds
        index.write_bytes(INDEX.replace(b"HARP", b"HAR2"))
        os.utime(index, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    second = await request(static, "/")

    assert re.fullmatch(r'"[^"]+"', first.headers["etag"])
    assert second.headers["etag"] != first.headers["etag"]


async def test_last_modified_is_in_gmt_whatever_the_local_time_zone(static, build, monkeypatch):
    os.utime(build / "index.html", (784111777, 784111777))
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    try:
        response = await request(static, "/")
    finally:
        monkeypatch.undo()
        time.tzset()

    assert response.headers["last-modified"] == "Sun, 06 Nov 1994 08:49:37 GMT"
    assert "content-encodings" not in response.headers


@pytest.mark.parametrize(
    "if_none_match",
    ["{etag}", "W/{etag}", "*", '"other", {etag}', '"other",W/{etag}', '"a,b" , {etag}'],
)
async def test_a_matching_if_none_match_is_answered_304_without_a_body(static, if_none_match):
    etag = (await request(static, HASHED)).headers["etag"]

    response = await request(static, HASHED, headers={"If-None-Match": if_none_match.format(etag=etag)})

    assert response.status == 304
    assert response.body == b""
    assert response.headers["etag"] == etag
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "content-type" not in response.headers
    assert "content-length" not in response.headers


async def test_if_none_match_lines_are_read_as_one_list(static):
    etag = (await request(static, "/")).headers["etag"]

    response = await request(static, "/", headers=CIMultiDict([("If-None-Match", '"a"'), ("If-None-Match", etag)]))

    assert response.status == 304


@pytest.mark.parametrize("if_none_match", ['"other"', "", "{bare}"])
async def test_another_etag_gets_the_whole_file(static, if_none_match):
    etag = (await request(static, "/")).headers["etag"]

    response = await request(static, "/", headers={"If-None-Match": if_none_match.format(bare=etag.strip('"'))})

    assert response.status == 200
    assert response.body == INDEX


async def test_head_answers_like_get_without_the_body(static):
    get = await request(static, HASHED)

    head = await request(static, HASHED, method="HEAD")

    assert head.status == 200
    assert head.body == b""
    assert head.headers == get.headers


@pytest.fixture
def compressed(build, prefix):
    asset = build / "assets" / "index-Cp_P-mlM.js"
    asset.with_name(asset.name + ".gz").write_bytes(GZIPPED)
    asset.with_name(asset.name + ".br").write_bytes(BROTLI)
    return Mounted(build, prefix)


@pytest.mark.parametrize(
    "accept_encoding, encoding",
    [
        ("gzip, deflate, br, zstd", "br"),
        ("gzip", "gzip"),
        ("br", "br"),
        ("GZIP", "gzip"),
        ("br;q=0, gzip", "gzip"),
        ("br; q=0.5, gzip; Q=0.8", "gzip"),
        ("br;q=0.8, gzip;q=0.8", "br"),
        ("*", "br"),
        ("*;q=0.5, br;q=0", "gzip"),
        ("gzip, *;q=0", "gzip"),
        ("identity;q=0, gzip;q=0.1", "gzip"),
        ("identity, br;q=0.5", None),
        ("identity;q=0.5, br", "br"),
        ("br;q=0, gzip;q=0", None),
        ("br;q=nonsense", None),
        ("deflate", None),
        ("identity", None),
        ("*;q=0", None),
        ("", None),
        (None, None),
    ],
)
async def test_the_best_encoding_the_client_accepts_is_served(compressed, accept_encoding, encoding):
    headers = {} if accept_encoding is None else {"Accept-Encoding": accept_encoding}

    response = await request(compressed, HASHED, headers=headers)

    assert response.status == 200
    assert response.headers.get("content-encoding") == encoding
    assert response.body == {"br": BROTLI, "gzip": GZIPPED, None: SCRIPT}[encoding]
    assert response.headers["content-length"] == str(len(response.body))
    assert response.headers["content-type"] == "text/javascript"
    assert response.headers["vary"] == "Accept-Encoding"
    assert "immutable" in response.headers["cache-control"]


async def test_accept_encoding_lines_are_read_as_one_list(compressed):
    headers = CIMultiDict([("Accept-Encoding", "deflate"), ("Accept-Encoding", "br")])

    response = await request(compressed, HASHED, headers=headers)

    assert response.headers["content-encoding"] == "br"


async def test_each_encoding_has_its_own_etag_which_answers_304(compressed):
    etags = {}
    for coding in ("br", "gzip", "identity"):
        etags[coding] = (await request(compressed, HASHED, headers={"Accept-Encoding": coding})).headers["etag"]
    assert len(set(etags.values())) == 3

    for coding, etag in etags.items():
        response = await request(compressed, HASHED, headers={"Accept-Encoding": coding, "If-None-Match": etag})
        assert response.status == 304
        assert response.headers["vary"] == "Accept-Encoding"
        assert "content-encoding" not in response.headers
    response = await request(compressed, HASHED, headers={"Accept-Encoding": "br", "If-None-Match": etags["gzip"]})
    assert response.status == 200


async def test_a_missing_sibling_falls_back_to_what_exists(static, build):
    (build / "index.html.gz").write_bytes(GZIPPED)

    assert (await request(static, "/", headers={"Accept-Encoding": "br, gzip"})).headers["content-encoding"] == "gzip"
    response = await request(static, "/", headers={"Accept-Encoding": "br, identity;q=0"})
    assert "content-encoding" not in response.headers
    assert response.body == INDEX


@pytest.mark.parametrize("suffix", [".gz", ".br"])
async def test_a_compressed_sibling_is_not_a_file_of_its_own(compressed, suffix):
    response = await request(compressed, HASHED + suffix)

    assert response.status == 404


@pytest.fixture
def secret(tmp_path):
    """A file next to the build, not in it."""
    path = tmp_path / "secret.txt"
    path.write_bytes(b"SECRET")
    return path


def assert_not_found(response):
    assert response.status == 404
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.body == b"Not found."


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt",
        "/assets/../../secret.txt",
        "/%2e%2e/secret.txt",
        "/%2E%2E%2Fsecret.txt",
        "/assets/..%2f..%2fsecret.txt",
        "//etc/passwd",
        "/%2Fetc%2Fpasswd",
        "//transactions",
        "/..",
        "/%2e%2e",
        "/secret.txt%00",
        "/index.html%00.js",
        "/transactions%00",
        "/..\\secret.txt",
        "/..%5csecret.txt",
        "/transactions%5c",
        "/%ff.js",
        pytest.param("/" + "a" * 5000 + ".js", id="name-too-long"),
    ],
)
async def test_a_path_leaving_the_build_or_malformed_is_not_found(static, secret, path):
    assert_not_found(await request(static, path))


async def test_an_asterisk_is_not_found(build):
    assert_not_found(await request(StaticFiles({"/": build}), "*"))


async def test_absolute_path_of_an_existing_file_is_not_found(static, secret):
    assert_not_found(await request(static, f"/{secret}"))


async def test_percent_encoding_is_decoded_once(static, build, secret):
    (build / "with space.txt").write_bytes(b"spaced")

    assert (await request(static, "/with%20space.txt")).body == b"spaced"
    assert_not_found(await request(static, "/%252e%252e/secret.txt"))


@pytest.mark.parametrize("link, path", [("leak.txt", "/leak.txt"), ("out/secret.txt", "/out/secret.txt")])
async def test_a_symbolic_link_leaving_the_build_is_not_found(static, build, secret, link, path):
    if "/" in link:
        (build / "out").symlink_to(secret.parent, target_is_directory=True)
    else:
        (build / link).symlink_to(secret)

    assert_not_found(await request(static, path))


async def test_an_index_linked_outside_the_build_is_not_served(static, build, secret):
    (build / "index.html").unlink()
    (build / "index.html").symlink_to(secret)

    assert_not_found(await request(static, "/transactions"))


async def test_a_sibling_linked_outside_the_build_is_ignored(static, build, secret):
    (build / "favicon.ico.br").symlink_to(secret)

    response = await request(static, "/favicon.ico", headers={"Accept-Encoding": "br"})

    assert response.body == b"icon"


async def test_a_symbolic_link_staying_in_the_build_is_served(static, build):
    (build / "linked.ico").symlink_to(build / "favicon.ico")

    assert (await request(static, "/linked.ico")).body == b"icon"


async def test_a_missing_file_is_not_found(static):
    assert_not_found(await request(static, "/assets/gone-12345678.js"))
    assert_not_found(await request(static, "/assets.d/x"))


async def test_head_on_a_missing_file_has_no_body(static):
    response = await request(static, "/nope.js", method="HEAD")

    assert response.status == 404
    assert response.headers["content-length"] == str(len(b"Not found."))
    assert response.body == b""


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
@pytest.mark.parametrize("path", ["/", HASHED, "/nope.js"])
async def test_only_get_and_head_are_allowed(static, method, path):
    response = await request(static, path, method=method)

    assert response.status == 405
    assert response.headers["allow"] == "GET, HEAD"
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert response.body == b"Method not allowed."


class SpyFile(io.BufferedReader):
    """A file the handler opened, keeping the threads that read it."""

    def __init__(self, path, opener):
        super().__init__(io.FileIO(path, opener=opener))
        self.path = Path(path)
        self.read_in = []

    def read(self, *args):
        self.read_in.append(threading.get_ident())
        return super().read(*args)

    def readinto(self, buffer):
        self.read_in.append(threading.get_ident())
        return super().readinto(buffer)


@pytest.fixture
def opened(monkeypatch):
    """Every file the handler opens."""
    files = []

    def spy(path, mode, opener=None):
        files.append(SpyFile(path, opener))
        return files[-1]

    monkeypatch.setattr(static_module, "open", spy, raising=False)
    return files


async def test_files_are_read_off_the_event_loop(static, large, opened):
    await request(static, "/large.bin")

    threads = [thread for file in opened for thread in file.read_in]
    assert threads and threading.get_ident() not in threads


async def test_a_very_long_path_is_refused_before_the_filesystem_is_asked(static, monkeypatch):
    # resolving a path costs the square of its number of segments: seconds of a worker thread for 64 kB
    asked = []
    monkeypatch.setattr(os.path, "realpath", lambda *args, **kwargs: asked.append(args))

    assert_not_found(await request(static, "/a" * 600 + ".js"))

    assert not asked


async def test_an_application_route_as_long_as_the_limit_gets_the_index(static, prefix):
    assert (await request(static, "/" + "a" * (1023 - len(prefix)))).body == INDEX


@pytest.mark.parametrize("path", ["//{index}", "/%2F{index}", "/..%2fweb/index.html", "/assets/../index.html"])
async def test_an_absolute_or_climbing_path_is_refused_even_when_it_leads_back_into_the_build(static, build, path):
    assert_not_found(await request(static, path.format(index=str(build / "index.html").lstrip("/"))))


BLOCK = 64 * 1024
LARGE = bytes(range(256)) * 1000


@pytest.fixture
def large(build):
    (build / "large.bin").write_bytes(LARGE)
    return build / "large.bin"


async def messages_of(static, path, *, method="GET", headers=None, after_each=lambda message: None):
    """The body messages of a response, ``after_each`` being called as the server takes each one."""
    messages = []

    async def asgi_send(message):
        messages.append(message)
        after_each(message)

    await static(HttpRequest(method=method, path=path, headers=headers or {}), asgi_send, connected)
    return [message for message in messages if message["type"] == "http.response.body"]


async def test_a_file_is_sent_in_blocks(static, large):
    bodies = await messages_of(static, "/large.bin")

    assert b"".join(message["body"] for message in bodies) == LARGE
    assert max(len(message["body"]) for message in bodies) == BLOCK
    assert [message.get("more_body", False) for message in bodies] == [True] * (len(bodies) - 1) + [False]


def _replace(file):
    (file.parent / "new").write_bytes(LARGE[::-1])
    (file.parent / "new").replace(file)


def _rewrite_in_place(file):
    stat = file.stat()
    file.write_bytes(LARGE[::-1])
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def _grow(file):
    with file.open("ab") as handle:
        handle.write(b"more")


def _replace_by_a_link(file):
    file.rename(file.parent / "moved")
    file.symlink_to(file.parent / "moved")


@pytest.mark.parametrize("change", [_replace, _rewrite_in_place, _grow, _replace_by_a_link, Path.unlink])
async def test_a_file_changed_during_a_transfer_leaves_the_response_unfinished(static, large, opened, change):
    bodies = []

    def change_once(message):
        if message["type"] == "http.response.body":
            bodies.append(message["body"])
            if len(bodies) == 2:
                change(large)

    messages = await messages_of(static, "/large.bin", after_each=change_once)

    # no last message, and nothing of another version
    assert [message["more_body"] for message in messages] == [True, True]
    assert b"".join(bodies) == LARGE[: 2 * BLOCK]
    assert all(file.closed for file in opened)


async def test_a_file_changed_while_its_last_block_is_read_leaves_the_response_unfinished(
    static, build, opened, monkeypatch
):
    original = SpyFile.read

    def change_then_read(file, *args):
        (build / "favicon.ico").write_bytes(b"ICON")
        return original(file, *args)

    monkeypatch.setattr(SpyFile, "read", change_then_read)

    assert await messages_of(static, "/favicon.ico") == []


@pytest.mark.parametrize("size", [0, BLOCK, BLOCK + 1])
async def test_a_file_truncated_during_a_transfer_leaves_the_response_unfinished(static, large, size):
    def truncate(message):
        if message["type"] == "http.response.body":
            os.truncate(large, size)

    bodies = await messages_of(static, "/large.bin", after_each=truncate)

    # no last message: the server closes the connection rather than let the body pass for a whole one
    assert all(message["more_body"] for message in bodies)
    assert sum(len(message["body"]) for message in bodies) < len(LARGE)


async def test_an_empty_file_is_sent_whole(static, build):
    (build / "empty.txt").write_bytes(b"")

    response = await request(static, "/empty.txt")

    assert response.status == 200
    assert response.headers["content-length"] == "0"
    assert response.body == b""
    assert (await messages_of(static, "/empty.txt"))[-1].get("more_body", False) is False


@pytest.mark.parametrize("method", ["GET", "HEAD"])
async def test_a_file_that_may_not_be_read_is_not_found(static, build, method):
    (build / "favicon.ico").chmod(0)

    response = await request(static, "/favicon.ico", method=method)

    assert response.status == 404
    assert response.body == (b"Not found." if method == "GET" else b"")


async def test_a_file_removed_between_the_check_and_the_read_is_not_found(static, build, monkeypatch):
    original = static_module._file_in

    def check_then_remove(root, relative):
        if file := original(root, relative):
            file.unlink()
        return file

    monkeypatch.setattr(static_module, "_file_in", check_then_remove)

    assert_not_found(await request(static, "/favicon.ico"))


async def test_a_file_whose_read_fails_is_not_found(static, opened, monkeypatch):
    def fail(file, buffer):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(SpyFile, "readinto", fail)

    assert_not_found(await request(static, "/favicon.ico"))
    assert opened and all(file.closed for file in opened)


@pytest.mark.parametrize(
    "unreadable, encoding, body",
    [
        ([".br"], "gzip", GZIPPED),
        ([".br", ".gz"], None, SCRIPT),
    ],
)
async def test_an_unreadable_sibling_falls_back_to_the_next_one_then_the_file(
    compressed, build, unreadable, encoding, body
):
    for suffix in unreadable:
        (build / f"assets/index-Cp_P-mlM.js{suffix}").chmod(0)

    response = await request(compressed, HASHED, headers={"Accept-Encoding": "br, gzip"})

    assert response.status == 200
    assert response.headers.get("content-encoding") == encoding
    assert response.body == body


@pytest.mark.parametrize("method, headers, status", [("HEAD", {}, 200), ("GET", {"If-None-Match": "*"}, 304)])
async def test_head_and_304_start_no_transfer(static, large, opened, method, headers, status):
    bodies = await messages_of(static, "/large.bin", method=method, headers=headers)

    assert [message["body"] for message in bodies] == [b""]
    assert not bodies[0].get("more_body", False)
    assert opened and all(file.closed for file in opened)


async def test_the_file_is_closed_once_sent(static, large, opened):
    await request(static, "/large.bin")

    assert opened and all(file.closed for file in opened)


async def test_the_file_is_closed_when_the_client_is_gone(static, large, opened):
    def gone(message):
        if message["type"] == "http.response.body":
            raise ConnectionResetError

    with pytest.raises(ConnectionResetError):
        await messages_of(static, "/large.bin", after_each=gone)

    assert opened and all(file.closed for file in opened)


@pytest.mark.parametrize("stuck_at", ["http.response.start", "http.response.body"])
async def test_the_file_is_closed_when_the_client_is_cut_by_the_send_timeout(static, large, opened, stuck_at):
    async def never_taken(message):
        if message["type"] == stuck_at:
            await asyncio.Event().wait()

    send = timed_send(never_taken, send_timeout=0.05, min_send_rate=0)

    with pytest.raises(SendTimedOut):
        await static(HttpRequest(path="/large.bin"), send, connected)

    assert opened and all(file.closed for file in opened)


async def test_the_file_is_closed_when_cancelled_during_its_transfer(static, large, opened):
    sending = asyncio.Event()

    async def never_taken(message):
        if message["type"] == "http.response.body":
            sending.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(static(HttpRequest(path="/large.bin"), never_taken, connected))
    await asyncio.wait_for(sending.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert opened and all(file.closed for file in opened)


class Client:
    """The ASGI receive of a client which leaves when told to."""

    def __init__(self):
        self.gone = asyncio.Event()

    async def __call__(self):
        await self.gone.wait()
        return {"type": "http.disconnect"}


@pytest.fixture
def held(monkeypatch):
    """Holds the reads of the handler, the first one having started, until released."""
    started, released = threading.Event(), threading.Event()
    original = SpyFile.readinto

    def readinto(file, buffer):
        started.set()
        released.wait(10)
        return original(file, buffer)

    monkeypatch.setattr(SpyFile, "readinto", readinto)
    yield started, released
    released.set()


@pytest.mark.parametrize("ended_by", ["reset", "cancellation"])
async def test_requests_ended_early_leave_nothing_behind_but_the_read_in_progress(
    static, large, opened, held, ended_by
):
    started, released = held
    client, messages = Client(), []

    async def asgi_send(message):
        messages.append(message)

    requests = [asyncio.create_task(static(HttpRequest(path="/large.bin"), asgi_send, client)) for _ in range(200)]
    assert await asyncio.to_thread(started.wait, 5)
    if ended_by == "reset":
        client.gone.set()
    else:
        for task in requests:
            task.cancel()
    # they end without waiting for the read in progress
    done, pending = await asyncio.wait(requests, timeout=5)
    released.set()
    assert not pending
    assert (await request(static, "/")).body == INDEX  # served after whatever they left

    assert messages == []
    assert [file.path.name for file in opened] == ["large.bin", "index.html", "index.html"]
    assert all(file.closed for file in opened)


async def test_a_client_gone_during_a_transfer_ends_it(static, large, monkeypatch):
    client, bodies, calls = Client(), [], []
    submit = static_module._READER.submit
    monkeypatch.setattr(static_module._READER, "submit", lambda *args: calls.append(args) or submit(*args))

    async def asgi_send(message):
        if message["type"] == "http.response.body":
            bodies.append(message)
            client.gone.set()
            await asyncio.sleep(0.01)  # the server still takes what is sent to a client that is gone

    await static(HttpRequest(path="/large.bin"), asgi_send, client)

    assert [message["more_body"] for message in bodies] == [True]
    assert len(calls) == 2  # the response, then one block: nothing is queued once the client is gone


async def test_no_watch_on_the_client_is_left_after_a_complete_transfer(static, large):
    client, watches, bodies = Client(), [], []

    async def asgi_receive():
        watches.append("started")
        try:
            return await client()
        finally:
            watches.append("ended")

    async def asgi_send(message):
        bodies.append(message.get("body", b""))

    await static(HttpRequest(path="/large.bin"), asgi_send, asgi_receive)
    await asyncio.sleep(0.01)  # the watch ends once the event loop runs again

    assert b"".join(bodies) == LARGE
    assert watches == ["started", "ended"]


async def test_the_default_thread_pool_is_left_to_the_others(static, large, opened, held):
    started, _ = held
    requests = [asyncio.create_task(static(HttpRequest(path="/large.bin"), AsyncMock(), connected)) for _ in range(100)]
    try:
        assert await asyncio.wait_for(asyncio.to_thread(started.wait, 5), 5)
        await asyncio.wait_for(asyncio.to_thread(lambda: None), 5)
    finally:
        for task in requests:
            task.cancel()


@pytest.fixture
def hashed(monkeypatch):
    """The name of each file the handler hashes."""
    names = []
    original = static_module.hashlib.file_digest

    def spy(file, algorithm):
        names.append(file.path.name)
        return original(file, algorithm)

    monkeypatch.setattr(static_module.hashlib, "file_digest", spy)
    return names


async def test_a_version_of_a_file_is_hashed_once(static, large, opened, hashed):
    responses = await asyncio.gather(*(request(static, "/large.bin") for _ in range(20)))

    assert {response.body for response in responses} == {LARGE}
    assert hashed == ["large.bin"]

    _replace(large)
    changed = await request(static, "/large.bin")
    assert changed.headers["etag"] != responses[0].headers["etag"]
    assert hashed == ["large.bin"] * 2


async def test_a_bounded_number_of_hashes_is_kept(static, opened, hashed, monkeypatch):
    monkeypatch.setattr(static_module, "MAX_ETAGS", 2)

    for path in ("/favicon.ico", "/", HASHED, HASHED, "/", "/favicon.ico"):
        await request(static, path)

    # the oldest one was forgotten
    assert hashed == ["favicon.ico", "index.html", "index-Cp_P-mlM.js", "favicon.ico"]


async def test_a_link_put_in_place_between_the_check_and_the_read_is_not_followed(static, secret, monkeypatch):
    original = static_module._file_in

    def check_then_link(root, relative):
        if file := original(root, relative):
            file.unlink()
            file.symlink_to(secret)
        return file

    monkeypatch.setattr(static_module, "_file_in", check_then_link)

    assert_not_found(await request(static, "/favicon.ico"))


async def test_a_read_failing_during_a_transfer_leaves_the_response_unfinished(static, large, opened, monkeypatch):
    def fail_after_the_first_block(message):
        def fail(file, *args):
            raise OSError(5, "Input/output error")

        if message["type"] == "http.response.body":
            monkeypatch.setattr(SpyFile, "read", fail)

    bodies = await messages_of(static, "/large.bin", after_each=fail_after_the_first_block)

    assert [message["more_body"] for message in bodies] == [True]
    assert opened and all(file.closed for file in opened)
