"""Cleartext HTTP/2 upgrades (``Upgrade: h2c``) are ignored and served over HTTP/1.1 (RFC 9110 §7.8)."""

import asyncio

import pytest

from .test_hypercorn_endings import http1, read_to_the_end, read_until, request

H2C = ("Connection: Upgrade, HTTP2-Settings", "HTTP2-Settings: AAMAAABkAAQCAAAAAAIAAAAA")


@pytest.mark.parametrize("upgrade", ["h2c", "H2C"])
async def test_h2c_upgrade_is_answered_over_http1(server, upgrade):
    sock = await http1(server, request("/hello", "GET", *H2C, f"Upgrade: {upgrade}"))
    assert (await read_until(sock, b"/hello\r\n0\r\n\r\n")).startswith(b"HTTP/1.1 200")

    # The connection stays usable.
    await asyncio.get_running_loop().sock_sendall(sock, request("/next", "GET", "Connection: close"))
    response = await read_to_the_end(sock)
    assert response.startswith(b"HTTP/1.1 200") and response.endswith(b"/next\r\n0\r\n\r\n")


async def test_h2c_upgrade_on_a_prior_knowledge_preface_is_ignored_too(server):
    preface = request("*", "PRI", *H2C, "Upgrade: h2c", "Connection: close").replace(b"HTTP/1.1", b"HTTP/2.0")
    assert (await read_to_the_end(await http1(server, preface))).startswith(b"HTTP/1.1 200")


@pytest.mark.parametrize(
    "framing, payload",
    [
        pytest.param("Content-Length: 14", b"hello-h2c-body", id="content-length"),
        pytest.param("Transfer-Encoding: chunked", b"5\r\nhello\r\n9\r\n-h2c-body\r\n0\r\n\r\n", id="chunked"),
    ],
)
async def test_h2c_upgrade_with_body_is_served_once_with_complete_body(server, framing, payload):
    server.answer.set()
    head = request("/read", "POST", *H2C, "Upgrade: h2c", framing, "Connection: close")
    response = await read_to_the_end(await http1(server, head, payload))
    assert response.startswith(b"HTTP/1.1 200")
    assert server.bodies.get_nowait() == b"hello-h2c-body"
    assert server.bodies.empty()
