"""
Response headers the upstream sends on several lines, against a real upstream on a socket, on every upstream
transport: each line reaches the client, in order within a name (#1589).
"""

from zlib import crc32

import httpx
import pytest

from harp.http import HttpRequest
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.proxy.tests.test_content_coding import served, transport  # noqa: F401
from harp_apps.proxy.tests.test_upstream_transports import RecordedResponses, cached, controller_for, read_all
from harp_apps.storage.services.blob_storages.memory import MemoryBlobStorage

REPEATED = [
    ("Set-Cookie", "session=1; Path=/; Expires=Wed, 21 Oct 2037 07:28:00 GMT"),
    ("Link", "</a>; rel=preload"),
    ("WWW-Authenticate", 'Basic realm="a"'),
    ("set-cookie", "csrf=2"),
    ("LINK", "</b>; rel=preload"),
    ("www-authenticate", 'Bearer realm="b", error="x"'),
    ("X-Same", "twice"),
    ("X-Same", "twice"),
]
NAMES = ["set-cookie", "link", "www-authenticate", "x-same"]
EXPECTED = {name: [value for key, value in REPEATED if key.lower() == name] for name in NAMES}


def reply(headers, *, status="200 OK", body=b"ok") -> bytes:
    lines = [f"HTTP/1.1 {status}", *(f"{name}: {value}" for name, value in headers), f"Content-Length: {len(body)}"]
    return "\r\n".join(lines).encode() + b"\r\n\r\n" + body


def lines_of(headers, names=NAMES) -> dict:
    """Every line of each name, from a response of the controller or of a client."""
    get = headers.get_list if hasattr(headers, "get_list") else lambda name: headers.getall(name, [])
    return {name: get(name) for name in names}


async def test_every_line_reaches_a_real_client(transport):  # noqa: F811
    async with RawServer(reply(REPEATED)) as server:
        async with served(controller_for(server.url, transport)) as url, httpx.AsyncClient() as client:
            response = await client.get(url)

        assert lines_of(response.headers) == EXPECTED
        assert len(response.headers.get_list("content-length")) <= 1


async def test_the_recorded_response_keeps_every_line(transport):  # noqa: F811
    async with RawServer(reply(REPEATED)) as server:
        recorded = RecordedResponses()
        controller = controller_for(server.url, transport, dispatcher=recorded)

        await read_all(await controller(HttpRequest()))

        assert lines_of(recorded.recorded[0].headers) == EXPECTED


DROPPED = [
    ("Server", "one"),
    ("server", "two"),
    ("Date", "Wed, 21 Oct 2015 07:28:00 GMT"),
    ("Date", "Thu, 22 Oct 2015 07:28:00 GMT"),
    ("Connection", "x-hop"),
    ("Connection", "x-other-hop"),
    ("X-Hop", "1"),
    ("X-Hop", "2"),
    ("X-Other-Hop", "3"),
    ("Keep-Alive", "timeout=1"),
    ("Keep-Alive", "max=2"),
]
DROPPED_NAMES = ["server", "date", "connection", "x-hop", "x-other-hop", "keep-alive"]


@pytest.mark.parametrize("use_cache", [False, True], ids=["without-cache", "with-cache"])
async def test_a_dropped_header_is_dropped_on_every_line(transport, use_cache):  # noqa: F811
    reply_ = reply([*DROPPED, ("Cache-Control", "max-age=300")])
    async with RawServer(reply_) as server:
        client = cached(transport) if use_cache else None
        controller = controller_for(server.url, transport, client=client)

        for _ in range(2):
            response = await controller(HttpRequest())
            await read_all(response)

            assert lines_of(response.headers, DROPPED_NAMES) == dict.fromkeys(DROPPED_NAMES, [])


# A response setting a cookie is never stored (ADR-0009): the hit is tested without them.
CACHEABLE = [(name, value) for name, value in REPEATED if name.lower() != "set-cookie"]
CACHEABLE += [("Cache-Control", "max-age=300"), ("Vary", "Origin"), ("Vary", "Accept-Language")]
CACHED_NAMES = ["link", "www-authenticate", "x-same", "vary", "cache-control"]
CACHED_EXPECTED = {name: [value for key, value in CACHEABLE if key.lower() == name] for name in CACHED_NAMES}


async def test_every_line_is_kept_on_a_cache_miss_then_on_a_hit(transport):  # noqa: F811
    async with RawServer(reply(CACHEABLE)) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        responses = []
        for _ in range(2):
            responses.append(await controller(HttpRequest()))
            await read_all(responses[-1])

        assert [r.headers["x-cache"] for r in responses] == ["MISS", "HIT"]
        assert [lines_of(r.headers, CACHED_NAMES) for r in responses] == [CACHED_EXPECTED] * 2
        assert len(server.requests) == 1


async def test_a_response_setting_cookies_keeps_every_line_through_the_cache(transport):  # noqa: F811
    async with RawServer(reply([*REPEATED, ("Cache-Control", "max-age=300")])) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        response = await controller(HttpRequest())
        await read_all(response)

        assert lines_of(response.headers) == EXPECTED


async def test_content_codings_on_several_lines_are_one_line_on_a_miss_and_a_hit(transport):  # noqa: F811
    headers = [("Content-Encoding", "gzip"), ("Content-Encoding", "br"), ("Cache-Control", "max-age=300")]
    async with RawServer(reply(headers)) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        for _ in range(2):
            response = await controller(HttpRequest())

            assert await read_all(response) == b"ok"
            assert response.headers.getall("content-encoding") == ["gzip, br"]


async def test_decodable_codings_on_several_lines_are_all_removed(transport):  # noqa: F811
    headers = [("Content-Encoding", "identity"), ("Content-Encoding", "identity")]
    async with RawServer(reply(headers)) as server:
        controller = controller_for(server.url, transport)

        response = await controller(HttpRequest())

        assert await read_all(response) == b"ok"
        assert response.headers.getall("content-encoding", []) == []


async def test_a_revalidation_answered_with_codings_on_several_lines_is_served(transport):  # noqa: F811
    stored = reply([("Cache-Control", "max-age=0"), ("ETag", '"v1"')])
    codings = [("Content-Encoding", "identity"), ("Content-Encoding", "identity")]
    not_modified = reply([("ETag", '"v1"'), *codings], status="304 Not Modified", body=b"")
    async with RawServer(stored, not_modified) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        for _ in range(2):
            response = await controller(HttpRequest())

            assert response.status == 200
            assert await read_all(response) == b"ok"


@pytest.mark.parametrize("note", ["not a note", "", "1 2"])
async def test_an_upstream_cannot_write_the_notes_the_cache_keeps(transport, note):  # noqa: F811
    headers = [("X-Harp-Lines-Link", note), ("Link", "</a>"), ("Cache-Control", "max-age=300")]
    async with RawServer(reply(headers)) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        for _ in range(2):
            response = await controller(HttpRequest())

            assert response.status == 200
            assert await read_all(response) == b"ok"
            assert response.headers.getall("link") == ["</a>"]


@pytest.mark.parametrize(
    ["revalidation", "expected"],
    [
        ([], ["</a>", "</b>"]),
        ([("Link", "</c>"), ("Link", "</d>")], ["</c>", "</d>"]),
        # one line, as long as the stored lines joined: it must not be cut where they were
        ([("Link", "</c>, </d>")], ["</c>, </d>"]),
    ],
    ids=["kept", "replaced-by-several", "replaced-by-one"],
)
async def test_a_revalidation_updates_the_lines(transport, revalidation, expected):  # noqa: F811
    stored = reply([("Cache-Control", "max-age=0"), ("ETag", '"v1"'), ("Link", "</a>"), ("Link", "</b>")])
    not_modified = reply([("ETag", '"v1"'), *revalidation], status="304 Not Modified", body=b"")
    async with RawServer(stored, not_modified) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        for _ in range(2):
            response = await controller(HttpRequest())
            await read_all(response)

        assert len(server.requests) == 2
        assert response.headers.getall("link") == expected


@pytest.mark.parametrize(
    "note", ["not a note", "", "{checksum}", "{checksum} x", "{checksum} 4", "{checksum} 3 5", "{checksum} -1 11"]
)
async def test_an_unreadable_note_leaves_the_stored_text_as_it_is(transport, note):  # noqa: F811
    async with RawServer(reply([("Cache-Control", "max-age=300"), ("Link", "</a>"), ("Link", "</b>")])) as server:
        blobs = MemoryBlobStorage()
        controller = controller_for(server.url, transport, client=cached(transport, blobs))
        await read_all(await controller(HttpRequest()))
        checksum = crc32(b"</a>, </b>")
        valid = f"x-harp-lines-link: {checksum} 4 4".encode()
        [stored] = [blob for blob in blobs._blobs.values() if valid in blob.data]
        stored.data = stored.data.replace(valid, f"x-harp-lines-link: {note.format(checksum=checksum)}".encode())

        response = await controller(HttpRequest())

        assert await read_all(response) == b"ok"
        assert response.headers["x-cache"] == "HIT"
        assert response.headers.getall("link") == ["</a>, </b>"]


async def test_connection_cannot_remove_the_notes_the_cache_keeps(transport):  # noqa: F811
    headers = [("Connection", "x-harp-lines-link"), ("Link", "</a>"), ("Link", "</b>")]
    async with RawServer(reply([*headers, ("Cache-Control", "max-age=300")])) as server:
        controller = controller_for(server.url, transport, client=cached(transport))

        for _ in range(2):
            response = await controller(HttpRequest())
            await read_all(response)

            assert response.headers.getall("link") == ["</a>", "</b>"]


@pytest.mark.parametrize("directive", ["no-cache", "private"])
async def test_an_excluded_header_leaves_no_trace_of_its_lines_in_the_cache(transport, directive):  # noqa: F811
    headers = [("Cache-Control", f'max-age=300, {directive}="X-Private"'), ("X-Private", "a"), ("X-Private", "b")]
    async with RawServer(reply(headers)) as server:
        blobs = MemoryBlobStorage()
        controller = controller_for(server.url, transport, client=cached(transport, blobs))

        response = await controller(HttpRequest())
        await read_all(response)

        stored = [blob.data for blob in blobs._blobs.values()]
        assert any(b"max-age=300" in data for data in stored)
        assert not [data for data in stored if b"lines-x-private" in data]
        assert not [name for name in response.headers if "x-private" in name.lower()]
