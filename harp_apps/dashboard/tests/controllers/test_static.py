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


@pytest.fixture
def static(build):
    return StaticFiles({"/": build})


class Response:
    def __init__(self, messages):
        start, *bodies = messages
        self.status = start["status"]
        self.headers = CIMultiDict((name.decode(), value.decode()) for name, value in start["headers"])
        self.body = b"".join(message.get("body", b"") for message in bodies)


async def request(static, path, *, method="GET", headers=None):
    messages = []

    async def asgi_send(message):
        messages.append(message)

    await static(HttpRequest(method=method, path=path, headers=headers or {}), asgi_send)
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
def compressed(build):
    asset = build / "assets" / "index-Cp_P-mlM.js"
    asset.with_name(asset.name + ".gz").write_bytes(GZIPPED)
    asset.with_name(asset.name + ".br").write_bytes(BROTLI)
    return StaticFiles({"/": build})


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


async def test_a_missing_sibling_falls_back_to_what_exists(build):
    (build / "index.html.gz").write_bytes(GZIPPED)
    static = StaticFiles({"/": build})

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
        "*",
    ],
)
async def test_a_path_leaving_the_build_or_malformed_is_not_found(static, secret, path):
    assert_not_found(await request(static, path))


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


async def test_an_application_route_as_long_as_the_limit_gets_the_index(static):
    assert (await request(static, "/" + "a" * 1023)).body == INDEX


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

    await static(HttpRequest(method=method, path=path, headers=headers or {}), asgi_send)
    return [message for message in messages if message["type"] == "http.response.body"]


async def test_a_file_is_sent_in_blocks(static, large):
    bodies = await messages_of(static, "/large.bin")

    assert b"".join(message["body"] for message in bodies) == LARGE
    assert max(len(message["body"]) for message in bodies) == BLOCK
    assert [message.get("more_body", False) for message in bodies] == [True] * (len(bodies) - 1) + [False]


async def test_a_file_replaced_during_a_transfer_is_sent_as_it_was(static, large):
    def replace(message):
        if message["type"] == "http.response.body":
            (large.parent / "new").write_bytes(b"new")
            (large.parent / "new").replace(large)

    bodies = await messages_of(static, "/large.bin", after_each=replace)

    assert b"".join(message["body"] for message in bodies) == LARGE


@pytest.mark.parametrize("size", [0, BLOCK, BLOCK + 1])
async def test_a_file_truncated_during_a_transfer_leaves_the_response_unfinished(static, large, size):
    def truncate(message):
        if message["type"] == "http.response.body":
            os.truncate(large, size)

    bodies = await messages_of(static, "/large.bin", after_each=truncate)

    # no last message: the server closes the connection rather than let the body pass for a whole one
    assert all(message["more_body"] for message in bodies)
    assert sum(len(message["body"]) for message in bodies) < len(LARGE)


async def test_a_file_grown_during_a_transfer_is_cut_at_the_announced_length(static, large):
    def grow(message):
        if message["type"] == "http.response.body":
            with large.open("ab") as file:
                file.write(b"more")

    bodies = await messages_of(static, "/large.bin", after_each=grow)

    assert b"".join(message["body"] for message in bodies) == LARGE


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
    assert [file.closed for file in opened] == [True]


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
    assert [file.closed for file in opened] == [True]


async def test_the_file_is_closed_once_sent(static, large, opened):
    await request(static, "/large.bin")

    assert [file.closed for file in opened] == [True]


async def test_the_file_is_closed_when_the_client_is_gone(static, large, opened):
    def gone(message):
        if message["type"] == "http.response.body":
            raise ConnectionResetError

    with pytest.raises(ConnectionResetError):
        await messages_of(static, "/large.bin", after_each=gone)

    assert [file.closed for file in opened] == [True]


@pytest.mark.parametrize("stuck_at", ["http.response.start", "http.response.body"])
async def test_the_file_is_closed_when_the_client_is_cut_by_the_send_timeout(static, large, opened, stuck_at):
    async def never_taken(message):
        if message["type"] == stuck_at:
            await asyncio.Event().wait()

    send = timed_send(never_taken, send_timeout=0.05, min_send_rate=0)

    with pytest.raises(SendTimedOut):
        await static(HttpRequest(path="/large.bin"), send)

    assert [file.closed for file in opened] == [True]


async def test_the_file_is_closed_when_cancelled_during_its_transfer(static, large, opened):
    sending = asyncio.Event()

    async def never_taken(message):
        if message["type"] == "http.response.body":
            sending.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(static(HttpRequest(path="/large.bin"), never_taken))
    await asyncio.wait_for(sending.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert [file.closed for file in opened] == [True]


async def test_the_file_is_closed_when_cancelled_while_it_is_hashed(static, large, opened, monkeypatch):
    hashing, cancelled = threading.Event(), threading.Event()
    original = SpyFile.readinto

    def held(file, buffer):
        hashing.set()
        cancelled.wait(5)
        return original(file, buffer)

    monkeypatch.setattr(SpyFile, "readinto", held)

    task = asyncio.create_task(static(HttpRequest(path="/large.bin"), AsyncMock()))
    await asyncio.to_thread(hashing.wait, 5)
    task.cancel()
    cancelled.set()
    with pytest.raises(asyncio.CancelledError):
        await task

    async def closed():
        while not opened[0].closed:
            await asyncio.sleep(0.01)

    await asyncio.wait_for(closed(), 5)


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
    assert [file.closed for file in opened] == [True]
