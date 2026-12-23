"""
What HARP relies on from the httpx transport under its client, checked against a raw local server.

Every transport in `TRANSPORT_TYPES` runs the same tests, stock `httpx.AsyncHTTPTransport` included as the reference.
A transport that cannot honour an argument refuses it at construction (see the last section), never ignores it.
"""

import asyncio
import gzip
import os
import socket
import ssl
import subprocess
from contextlib import asynccontextmanager

import httpx
import pytest

from harp_apps.http_client.tests.raw_server import OK, RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class

AIOHTTP = "harp_apps.http_client.aiohttp_transport.AiohttpTransport"


@pytest.fixture(params=TRANSPORT_TYPES)
def transport_type(request):
    return request.param


@pytest.fixture
async def make_transport(transport_type):
    transports = []

    def make(**arguments):
        transports.append(transport_class(transport_type)(**arguments))
        return transports[-1]

    yield make
    for transport in transports:
        await transport.aclose()


@pytest.fixture
def transport(make_transport):
    return make_transport()


async def send(transport, request) -> tuple[httpx.Response, bytes]:
    """The response and its body as the transport delivered it (not decoded)."""
    response = await transport.handle_async_request(request)
    raw = b"".join([chunk async for chunk in response.aiter_raw()])
    await response.aclose()
    return response, raw


def get(url, **kwargs):
    return httpx.Request("GET", url, **kwargs)


# --- what goes out ---------------------------------------------------------------------------------------------------


async def test_request_line_headers_and_body_are_sent_as_given(transport):
    headers = [("host", "stub"), ("X-B", "1"), ("x-a", "2"), ("X-B", "3"), ("X-Mixed-Case", "v")]
    async with RawServer() as server:
        await send(transport, httpx.Request("POST", server.url + "/path?q=1", headers=headers, content=b"payload"))
    head, _, body = server.requests[0].partition(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    assert lines[0] == b"POST /path?q=1 HTTP/1.1"
    assert lines[1:] == [b"host: stub", b"X-B: 1", b"x-a: 2", b"X-B: 3", b"X-Mixed-Case: v", b"Content-Length: 7"]
    assert body == b"payload"


@pytest.mark.parametrize(
    "target",
    [
        "/admin%3Bx=1",
        "/admin%3B/users",
        "/a%2eb/%2E%2e/c",
        "/a%3Ab",
        "/%61dmin",
        "/caf%c3%a9",
        "/caf%C3%A9",
        "/p?q=%3B%61&r=a%2Bb&s=%c3%a9",
        "/a%2Fb%20c",
        "/a;b=c",
    ],
)
async def test_path_and_query_are_sent_as_received(transport, target):
    async with RawServer() as server:
        await send(transport, get(server.url + target, headers=[("host", "stub")]))
    assert _head(server)[0] == b"GET " + target.encode() + b" HTTP/1.1"


async def test_no_header_is_added_on_its_own(transport):
    async with RawServer() as server:
        await send(transport, get(server.url, headers=[("host", "stub")]))
    names = {line.split(b":")[0].lower() for line in server.requests[0].split(b"\r\n")[1:] if line}
    assert names == {b"host"}


async def _send_with_client(transport, url, **kwargs):
    """Through an httpx client, which turns the credentials of the url into an Authorization header."""
    async with httpx.AsyncClient(transport=transport) as client:
        await client.get(url, **kwargs)


def _head(server) -> list[bytes]:
    return server.requests[0].partition(b"\r\n\r\n")[0].split(b"\r\n")


async def test_url_credentials_are_sent_as_basic_authorization_only(transport):
    async with RawServer() as server:
        await _send_with_client(transport, server.url.replace("//", "//user:p%40ss@") + "/a?q=1")
    lines = _head(server)
    assert lines[0] == b"GET /a?q=1 HTTP/1.1"
    assert [line for line in lines if line.lower().startswith(b"authorization")] == [
        b"Authorization: Basic dXNlcjpwQHNz"
    ]
    assert not [line for line in lines if b"@" in line]


async def test_authorization_on_the_request_is_kept_whatever_the_url_carries(transport):
    async with RawServer() as server:
        url = server.url.replace("//", "//user:pass@")
        await send(transport, get(url, headers=[("host", "stub"), ("Authorization", "Bearer token")]))
    lines = _head(server)
    assert lines[0] == b"GET / HTTP/1.1"
    assert [line for line in lines if line.lower().startswith(b"authorization")] == [b"Authorization: Bearer token"]
    assert not [line for line in lines if b"@" in line]


async def test_request_without_body_has_none(transport):
    async with RawServer() as server:
        await send(transport, get(server.url, headers=[("host", "stub")]))
    assert server.requests[0].endswith(b"\r\n\r\n")


async def test_streamed_request_body_is_sent_chunked(transport):
    async def body():
        yield b"abc"
        yield b"def"

    async with RawServer() as server:
        await send(transport, httpx.Request("POST", server.url, headers=[("host", "stub")], content=body()))
    head, _, sent = server.requests[0].partition(b"\r\n\r\n")
    assert b"Transfer-Encoding: chunked" in head
    assert sent.replace(b"\r\n", b"") == b"abcdef"


# --- what comes back -------------------------------------------------------------------------------------------------


async def test_status_reason_and_body(transport):
    reply = b"HTTP/1.1 418 I'm a teapot\r\nContent-Length: 4\r\n\r\ntea!"
    async with RawServer(reply) as server:
        response, raw = await send(transport, get(server.url))
    assert (response.status_code, response.reason_phrase, raw) == (418, "I'm a teapot", b"tea!")


async def test_response_headers_keep_order_duplicates_and_casing(transport):
    reply = b"HTTP/1.1 200 OK\r\nX-B: 1\r\nSet-Cookie: a=1\r\nx-a: 2\r\nSet-Cookie: b=2\r\nContent-Length: 0\r\n\r\n"
    async with RawServer(reply) as server:
        response, _ = await send(transport, get(server.url))
    assert response.headers.raw == [
        (b"X-B", b"1"),
        (b"Set-Cookie", b"a=1"),
        (b"x-a", b"2"),
        (b"Set-Cookie", b"b=2"),
        (b"Content-Length", b"0"),
    ]


async def test_body_is_delivered_undecoded(transport):
    body = gzip.compress(b"hello hello hello")
    reply = b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: %d\r\n\r\n" % len(body) + body
    async with RawServer(reply) as server:
        response, raw = await send(transport, get(server.url))
    assert response.headers["content-encoding"] == "gzip"
    assert raw == body


async def test_content_is_decoded_by_httpx_on_read(transport):
    body = gzip.compress(b"hello hello hello")
    reply = b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: %d\r\n\r\n" % len(body) + body
    async with RawServer(reply) as server:
        response = await transport.handle_async_request(get(server.url))
        await response.aread()
    assert response.content == b"hello hello hello"


async def test_chunked_response_body(transport):
    reply = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n4\r\ndefg\r\n0\r\n\r\n"
    async with RawServer(reply) as server:
        response, raw = await send(transport, get(server.url))
    assert raw == b"abcdefg"
    assert response.headers["transfer-encoding"] == "chunked"


async def test_response_without_length_ends_with_the_connection(transport):
    async with RawServer(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nuntil the end", close=True) as server:
        _, raw = await send(transport, get(server.url))
    assert raw == b"until the end"


async def test_head_response_has_no_body(transport):
    async with RawServer(b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n") as server:
        response, raw = await send(transport, httpx.Request("HEAD", server.url))
    assert (response.headers["content-length"], raw) == ("10", b"")


async def test_redirects_are_not_followed(transport):
    reply = b"HTTP/1.1 302 Found\r\nLocation: /elsewhere\r\nContent-Length: 0\r\n\r\n"
    async with RawServer(reply) as server:
        response, _ = await send(transport, get(server.url))
    assert (response.status_code, response.headers["location"]) == (302, "/elsewhere")
    assert len(server.requests) == 1


# --- pool and keep-alive ---------------------------------------------------------------------------------------------


async def test_connections_are_kept_alive(transport):
    async with RawServer() as server:
        for _ in range(3):
            await send(transport, get(server.url))
    assert (len(server.requests), server.connections) == (3, 1)


async def test_connections_are_bounded_by_the_pool_limit(make_transport):
    transport = make_transport(limits=httpx.Limits(max_connections=2))
    async with RawServer(delay=0.1) as server:
        await asyncio.gather(*(send(transport, get(server.url)) for _ in range(6)))
    assert (len(server.requests), server.max_in_flight) == (6, 2)


async def test_waiting_for_the_pool_is_a_timeout(make_transport):
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    timeout = {"connect": 5, "read": 5, "write": 5, "pool": 0.2}
    async with RawServer(delay=1) as server:
        slow = asyncio.ensure_future(send(transport, get(server.url, extensions={"timeout": timeout})))
        await asyncio.sleep(0.1)
        with pytest.raises(httpx.TimeoutException):
            await send(transport, get(server.url, extensions={"timeout": timeout}))
        await slow


# --- timeouts and errors, as the exceptions the proxy answers for ----------------------------------------------------


async def test_read_timeout(transport):
    async with RawServer(delay=1) as server:
        request = get(server.url, extensions={"timeout": {"read": 0.1, "connect": 1, "write": 1, "pool": 1}})
        with pytest.raises(httpx.ReadTimeout):
            await send(transport, request)


async def test_connect_timeout(transport):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(0)  # never accepts: once the queue is full, connections hang
    fillers = []
    try:
        for _ in range(3):
            filler = socket.socket()
            filler.setblocking(False)
            filler.connect_ex(listener.getsockname())
            fillers.append(filler)
        request = get(
            f"http://127.0.0.1:{listener.getsockname()[1]}",
            extensions={"timeout": {"connect": 0.2, "read": 1, "write": 1, "pool": 1}},
        )
        with pytest.raises(httpx.ConnectTimeout):
            await send(transport, request)
    finally:
        for filler in fillers:
            filler.close()
        listener.close()


async def test_connection_refused_is_a_connect_error(transport):
    with pytest.raises(httpx.ConnectError):
        await send(transport, get("http://127.0.0.1:1"))


async def test_connection_reset_is_a_network_error(transport):
    async with RawServer(reset=True) as server:
        with pytest.raises(httpx.NetworkError):
            await send(transport, get(server.url))


async def test_server_closing_without_answer_is_a_remote_protocol_error(transport):
    async with RawServer(b"") as server:
        with pytest.raises(httpx.RemoteProtocolError):
            await send(transport, get(server.url))


async def test_garbage_answer_is_a_remote_protocol_error(transport):
    async with RawServer(b"not http at all\r\n\r\n") as server:
        with pytest.raises(httpx.RemoteProtocolError):
            await send(transport, get(server.url))


async def test_body_cut_short_is_a_remote_protocol_error(transport):
    async with RawServer(b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc", close=True) as server:
        with pytest.raises(httpx.RemoteProtocolError):
            await send(transport, get(server.url))


# --- TLS -------------------------------------------------------------------------------------------------------------


@pytest.fixture
def tls_certificate(tmp_path):
    key, certificate = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1"]
        + ["-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(key), "-out", str(certificate)],
        check=True,
        capture_output=True,
    )
    return key, certificate


@pytest.fixture
def tls(tls_certificate):
    key, certificate = tls_certificate
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    return context


async def test_certificate_is_verified_by_default(transport, tls):
    async with RawServer(ssl_context=tls) as server:
        with pytest.raises(httpx.ConnectError):
            await send(transport, get(server.url))


async def test_ssl_cert_file_is_trusted_like_httpx_does(transport_type, tls, tls_certificate, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", str(tls_certificate[1]))
    transport = transport_class(transport_type)()  # built after the environment is set, as httpx reads it then
    try:
        async with RawServer(ssl_context=tls) as server:
            response, raw = await send(transport, get(server.url))
    finally:
        await transport.aclose()
    assert (response.status_code, raw) == (200, b"ok")


async def test_ssl_cert_dir_is_trusted_like_httpx_does(transport_type, tls, tls_certificate, tmp_path, monkeypatch):
    certificates = tmp_path / "certs"
    certificates.mkdir()
    subject_hash = subprocess.run(
        ["openssl", "x509", "-noout", "-subject_hash", "-in", str(tls_certificate[1])],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    (certificates / f"{subject_hash}.0").write_bytes(tls_certificate[1].read_bytes())
    monkeypatch.setenv("SSL_CERT_DIR", str(certificates))
    transport = transport_class(transport_type)()
    try:
        async with RawServer(ssl_context=tls) as server:
            response, raw = await send(transport, get(server.url))
    finally:
        await transport.aclose()
    assert (response.status_code, raw) == (200, b"ok")


async def test_verification_can_be_turned_off(make_transport, tls):
    transport = make_transport(verify=False)
    async with RawServer(ssl_context=tls) as server:
        response, raw = await send(transport, get(server.url))
    assert (response.status_code, raw) == (200, b"ok")


# --- arguments: honoured or refused, never ignored -------------------------------------------------------------------


def test_unknown_argument_is_refused(transport_type):
    with pytest.raises(TypeError):
        transport_class(transport_type)(no_such_argument=1)


def test_retries_are_accepted_at_zero(transport_type):
    transport_class(transport_type)(retries=0)


@pytest.mark.parametrize("transport_type", [AIOHTTP])
def test_aiohttp_refuses_what_it_cannot_honour(transport_type):
    cls = transport_class(transport_type)
    with pytest.raises(ValueError, match="retries"):
        cls(retries=1)
    with pytest.raises(ValueError, match="max_keepalive_connections"):
        cls(limits=httpx.Limits(max_keepalive_connections=20))
    with pytest.raises(ValueError, match="verify"):
        cls(verify="/path/to/ca.pem")
    with pytest.raises(ValueError, match="http2"):
        cls(http2=True)


@pytest.mark.parametrize("transport_type", [AIOHTTP])
@pytest.mark.parametrize(
    "arguments",
    [
        {"http1": False},
        {"cert": "/path/to/client.pem"},
        {"proxy": "http://proxy:3128"},
        {"uds": "/run/api.sock"},
        {"local_address": "127.0.0.1"},
        {"socket_options": [(1, 2, 3)]},
        {"trust_env": False},
        {"retries": 1},
        {"limits": httpx.Limits(max_keepalive_connections=20)},
        {"verify": "/path/to/ca.pem"},
        {"http2": True},
    ],
)
def test_aiohttp_refusals_name_the_httpx_transport_as_the_way_out(transport_type, arguments):
    with pytest.raises(ValueError, match=r"httpx\.AsyncHTTPTransport"):
        transport_class(transport_type)(**arguments)


@pytest.mark.parametrize("transport_type", [AIOHTTP])
def test_aiohttp_accepts_the_httpx_defaults_it_honours(transport_type):
    transport_class(transport_type)(http1=True, http2=False, verify=True, retries=0)


@pytest.mark.parametrize("transport_type", [AIOHTTP])
def test_aiohttp_verify_true_trusts_certifi_like_httpx(transport_type):
    import certifi

    ours = transport_class(transport_type)(verify=True)._verify
    expected = ssl.create_default_context(cafile=certifi.where())

    assert isinstance(ours, ssl.SSLContext)
    assert {c["serialNumber"] for c in ours.get_ca_certs()} == {c["serialNumber"] for c in expected.get_ca_certs()}


# --- what the proxy does with those errors ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "server",
    [
        {"reset": True},
        {"replies": (b"",)},
        {"replies": (b"not http at all\r\n\r\n",)},
        {"replies": (b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc",), "close": True},
        {"delay": 1},
    ],
    ids=["reset", "closed", "garbage", "body-cut-short", "read-timeout"],
)
async def test_failures_are_classified_as_network_errors_by_the_proxy(transport, server):
    """Liveness, `break_on` and the mid-body path all classify through this one function, on every transport."""
    from harp_apps.proxy.controllers import _get_base_network_error_type

    timeout = {"read": 0.1, "connect": 1, "write": 1, "pool": 1}
    options = dict(server)
    async with RawServer(*options.pop("replies", ()), **options) as running:
        with pytest.raises(httpx.TransportError) as caught:
            await send(transport, get(running.url, extensions={"timeout": timeout}))
    assert _get_base_network_error_type(type(caught.value)) is not None


async def test_connection_refused_is_classified_as_a_network_error_by_the_proxy(transport):
    from harp_apps.proxy.controllers import _get_base_network_error_type

    with pytest.raises(httpx.TransportError) as caught:
        await send(transport, get("http://127.0.0.1:1"))
    assert _get_base_network_error_type(type(caught.value)) is not None


# --- what the proxy must survive from real upstreams -----------------------------------------------------------------


def test_the_c_parser_is_tested(monkeypatch):
    """The malformed-chunk behaviour below differs with aiohttp's pure Python parser: test the one that ships."""
    assert not os.environ.get("AIOHTTP_NO_EXTENSIONS")


async def test_malformed_chunk_ends_as_a_mid_body_failure_within_the_read_timeout(transport):
    reply = (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n", b"zz\r\nxx\r\n0\r\n\r\n")
    timeout = {"read": 1, "connect": 1, "write": 1, "pool": 1}
    async with RawServer(reply, close=True) as server:
        with pytest.raises(httpx.TransportError):
            await asyncio.wait_for(send(transport, get(server.url, extensions={"timeout": timeout})), 4)


async def test_a_large_header_is_accepted(transport):
    reply = b"HTTP/1.1 200 OK\r\nSet-Cookie: session=" + b"x" * 15000 + b"\r\nContent-Length: 2\r\n\r\nok"
    async with RawServer(reply) as server:
        response, raw = await send(transport, get(server.url))
    assert (len(response.headers["set-cookie"]), raw) == (15008, b"ok")


async def test_many_headers_are_accepted(transport):
    headers = b"".join(b"X-%d: v\r\n" % i for i in range(140))
    async with RawServer(b"HTTP/1.1 200 OK\r\n" + headers + b"Content-Length: 2\r\n\r\nok") as server:
        response, raw = await send(transport, get(server.url))
    assert (len(response.headers), raw) == (141, b"ok")


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_refuses_a_header_line_beyond_the_limit(transport):
    """Bounds the memory a hostile upstream can make the proxy hold for one response head (httpx has its own way)."""
    reply = b"HTTP/1.1 200 OK\r\nX-Big: " + b"x" * 100000 + b"\r\nContent-Length: 2\r\n\r\nok"
    async with RawServer(reply) as server:
        with pytest.raises(httpx.RemoteProtocolError):
            await send(transport, get(server.url))


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_refuses_more_than_256_headers(make_transport):
    headers = b"".join(b"X-%d: v\r\n" % i for i in range(300))
    async with RawServer(b"HTTP/1.1 200 OK\r\n" + headers + b"Content-Length: 2\r\n\r\nok") as server:
        with pytest.raises(httpx.RemoteProtocolError):
            await send(make_transport(), get(server.url))


async def test_several_distinct_content_lengths_are_refused_before_sending(transport):
    headers = [("host", "stub"), ("content-length", "3"), ("Content-Length", "4")]
    async with RawServer() as server:
        with pytest.raises(httpx.LocalProtocolError):
            await send(transport, httpx.Request("POST", server.url, headers=headers, content=b"abc"))
    assert server.requests == []


@pytest.mark.parametrize("transport_type", [AIOHTTP])
def test_ssl_cert_file_pointing_nowhere_fails_at_startup_naming_the_variable(transport_type, monkeypatch):
    """httpx fails at startup too (with a bare FileNotFoundError): the transport must not fall back to certifi."""
    monkeypatch.setenv("SSL_CERT_FILE", "/no/such/ca.pem")
    with pytest.raises(ValueError, match="SSL_CERT_FILE"):
        transport_class(transport_type)()


async def test_request_headers_repeated_with_different_casing_are_all_sent(transport):
    headers = [("host", "stub"), ("X-Dup", "1"), ("x-dup", "2"), ("X-DUP", "3")]
    async with RawServer() as server:
        await send(transport, get(server.url, headers=headers))
    assert server.requests[0].split(b"\r\n")[1:5] == [b"host: stub", b"X-Dup: 1", b"x-dup: 2", b"X-DUP: 3"]


async def test_a_header_that_cannot_be_sent_is_a_transport_error(transport):
    async with RawServer() as server:
        request = get(server.url, headers=[("host", "stub"), ("x-bad", "a\r\nInjected: 1")])
        with pytest.raises(httpx.TransportError):
            await send(transport, request)
    assert server.requests == []


def test_aiohttp_processing_errors_are_translated_as_protocol_errors():
    import aiohttp

    from harp_apps.http_client.aiohttp_transport import _translate

    error = _translate(aiohttp.http_exceptions.TransferEncodingError("bad chunk"), get("http://x"))

    assert isinstance(error, httpx.RemoteProtocolError)


# --- Expect ----------------------------------------------------------------------------------------------------------


async def _chunks():
    yield b"pay"
    yield b"load"


@pytest.mark.parametrize("value", ["100-continue", "100-Continue"])
@pytest.mark.parametrize(
    ["body", "sent"],
    [(lambda: b"payload", b"payload"), (_chunks, b"pay\r\nload\r\n"), (lambda: None, b"")],
    ids=["body", "streamed-body", "no-body"],
)
async def test_an_expect_header_never_holds_the_request_nor_its_connection(make_transport, value, body, sent):
    """The upstream never sends `100 Continue`: waiting for it would last forever, the read timeout not being started."""
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    async with RawServer() as server:
        for _ in range(2):
            request = httpx.Request("POST", server.url, headers=[("host", "stub"), ("eXpect", value)], content=body())
            request.extensions["timeout"] = {"read": 1, "connect": 1, "write": 1, "pool": 1}
            response, _ = await asyncio.wait_for(send(transport, request), timeout=3)
            assert response.status_code == 200
    assert [request.partition(b"\r\n\r\n")[2] for request in server.requests] == [sent, sent]


# --- the wait for the response head ----------------------------------------------------------------------------------

READ_TIMEOUT = 0.4
HANGING = 3  # a request still waiting by then is not bounded
EARLY_HINTS = b"HTTP/1.1 103 Early Hints\r\nLink: </a.css>\r\n\r\n"
LARGE = 20 * 1024 * 1024  # more than the kernel takes for an upstream that does not read


def patient(request, read=READ_TIMEOUT):
    """The request, with that time to wait for the upstream (and as long for httpx's own `write` timeout)."""
    request.extensions["timeout"] = {"read": read, "connect": 1, "write": read, "pool": 1}
    return request


def upload(url, body):
    return httpx.Request("POST", url, headers=[("host", "stub")], content=body)


async def _large_chunks():
    for _ in range(LARGE // 2**18):
        yield b"x" * 2**18


@asynccontextmanager
async def upstream(handle, ssl=None):
    """The url of a raw server running `handle(reader, writer)`: it reads the body, or does not, as the test says."""
    writers = []

    async def run(reader, writer):
        writers.append(writer)
        try:
            await handle(reader, writer)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2**17)  # small, so that reading shows at the other end
    listener.bind(("127.0.0.1", 0))
    server = await asyncio.start_server(run, sock=listener, ssl=ssl)
    try:
        yield f"{'https' if ssl else 'http'}://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.close()
        for writer in writers:
            writer.transport.abort()
        await server.wait_closed()


@pytest.mark.parametrize(
    "parts",
    [
        (OK,),
        (b"HTTP/1.1 200 OK\r\nContent-", b"Length: 2\r\n\r\nok"),
        (EARLY_HINTS, OK),
        (EARLY_HINTS, EARLY_HINTS, b"HTTP/1.1 102 Processing\r\n\r\n", OK),
        (EARLY_HINTS + b"HTTP/1.1 200 OK\r\n", b"Content-Length: 2\r\n\r\nok"),
        (EARLY_HINTS + OK,),
    ],
    ids=["slow", "in-two-parts", "interim", "several-interims", "interim-and-half-a-head", "interim-and-response"],
)
@pytest.mark.parametrize("body", [None, b"payload"], ids=["no-body", "body"])
async def test_a_slow_head_is_waited_for_from_the_last_answer(make_transport, parts, body):
    """Whatever the upstream sends restarts the wait: the whole takes longer than the read timeout."""
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    pause = READ_TIMEOUT / 2
    async with RawServer(parts, delay=pause, part_pause=pause) as server:
        for _ in range(2):
            response, raw = await send(transport, patient(upload(server.url, body)))
            assert (response.status_code, raw) == (200, b"ok")
    assert server.connections == 1  # kept alive


async def test_a_connection_idle_longer_than_the_read_timeout_is_reused(transport):
    async with RawServer((EARLY_HINTS, OK)) as server:
        for _ in range(2):
            await send(transport, patient(upload(server.url, b"payload")))
            await asyncio.sleep(1.25 * READ_TIMEOUT)
    assert (len(server.requests), server.connections) == (2, 1)


@pytest.mark.parametrize(
    "parts",
    [(EARLY_HINTS, OK), (EARLY_HINTS * 2, OK), (EARLY_HINTS + b"HTTP/1.1 200", OK), (b"HTTP/1.1 200", OK)],
    ids=["interim", "several-interims", "interim-and-half-a-head", "half-a-head"],
)
@pytest.mark.parametrize("body", [None, b"payload", _chunks], ids=["no-body", "body", "streamed-body"])
async def test_an_upstream_silent_after_a_first_answer_is_a_read_timeout(make_transport, parts, body):
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    async with RawServer(parts, OK, part_pause=HANGING) as server:
        request = patient(upload(server.url, body() if callable(body) else body))
        with pytest.raises(httpx.ReadTimeout):
            await asyncio.wait_for(send(transport, request), HANGING)
        response, _ = await asyncio.wait_for(send(transport, patient(get(server.url))), HANGING)  # its slot is free
    assert (response.status_code, server.connections) == (200, 2)


async def test_without_a_read_timeout_the_head_is_waited_for(make_transport):
    transport = make_transport()
    async with RawServer((EARLY_HINTS, OK), part_pause=HANGING) as server:
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(send(transport, patient(get(server.url), read=None)), 2 * READ_TIMEOUT)


async def test_a_switching_protocols_answer_ends_the_wait(transport):
    reply = b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: x\r\nConnection: upgrade\r\n\r\n"
    async with RawServer(reply) as server:
        request = patient(get(server.url, headers=[("host", "stub"), ("upgrade", "x"), ("connection", "upgrade")]))
        response = await asyncio.wait_for(transport.handle_async_request(request), HANGING)
        await response.aclose()
    assert response.status_code == 101


# --- the request body: progress matters, not the total time ----------------------------------------------------------


def reluctant_upstream(answer=b"", leave=False, **options):
    """An upstream that sends the answer (and its end, to leave) to a POST, and never reads its body."""

    async def handle(reader, writer):
        if (await reader.readuntil(b"\r\n\r\n")).startswith(b"GET"):
            writer.write(OK)
            return
        writer.write(answer)
        if leave:
            writer.write_eof()
        await asyncio.Event().wait()

    return upstream(handle, **options)


def open_files() -> int:
    return len(os.listdir("/dev/fd"))


async def assert_only_the_upstream_holds_its_side(before: int):
    """The transport closed its socket. Closed nicely, it would stay open until the upstream reads what is left."""
    for _ in range(50):
        if open_files() == before + 1:
            return
        await asyncio.sleep(0.01)
    assert open_files() == before + 1


def large_upload(url, kind):
    request = upload(url, _large_chunks() if kind == "streamed" else b"x" * LARGE)
    if kind == "one-chunk":
        request.headers["transfer-encoding"] = "chunked"
        del request.headers["content-length"]
    return request


@pytest.mark.parametrize(
    "answer",
    [{}, {"answer": EARLY_HINTS}, {"answer": b"HTTP/1.1 200"}, {"answer": EARLY_HINTS, "leave": True}],
    ids=["silent", "interim", "half-a-head", "interim-and-end"],
)
@pytest.mark.parametrize("kind", ["bytes", "streamed", "one-chunk"])
async def test_a_body_never_read_is_a_timeout(transport_type, make_transport, kind, answer):
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    async with reluctant_upstream(**answer) as url:
        before = open_files()
        # httpx names its own after the write
        with pytest.raises(httpx.ReadTimeout if transport_type == AIOHTTP else httpx.WriteTimeout):
            await asyncio.wait_for(send(transport, patient(large_upload(url, kind))), HANGING)
        await assert_only_the_upstream_holds_its_side(before)
        response, _ = await asyncio.wait_for(send(transport, patient(get(url))), HANGING)  # its slot is free
    assert response.status_code == 200


async def test_a_body_never_read_is_a_timeout_over_tls(make_transport, tls):
    transport = make_transport(limits=httpx.Limits(max_connections=1), verify=False)
    async with reluctant_upstream(ssl=tls) as url:
        before = open_files()
        with pytest.raises(httpx.TimeoutException):
            await asyncio.wait_for(send(transport, patient(large_upload(url, "bytes"))), HANGING)
        await assert_only_the_upstream_holds_its_side(before)


async def test_a_client_leaving_during_a_body_never_read_frees_the_connection(make_transport):
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    async with reluctant_upstream() as url:
        before = open_files()
        sending = asyncio.ensure_future(send(transport, patient(large_upload(url, "bytes"), read=None)))
        await asyncio.sleep(READ_TIMEOUT)
        sending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await sending
        await assert_only_the_upstream_holds_its_side(before)
        response, _ = await asyncio.wait_for(send(transport, patient(get(url))), HANGING)
    assert response.status_code == 200


async def test_a_client_leaving_after_an_interim_answer_frees_the_connection(make_transport):
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    async with RawServer((EARLY_HINTS, OK), OK, part_pause=HANGING) as server:
        waiting = asyncio.ensure_future(send(transport, patient(get(server.url), read=None)))
        await asyncio.sleep(READ_TIMEOUT / 2)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        response, _ = await asyncio.wait_for(send(transport, patient(get(server.url))), HANGING)
    assert response.status_code == 200


@pytest.mark.parametrize("transport_type", [AIOHTTP])
@pytest.mark.parametrize("kind", ["bytes", "streamed"])
async def test_aiohttp_gives_an_answer_sent_before_the_body_is_read(make_transport, kind):
    """Such as a 413. httpx only reads it once the body is written, and times out."""
    transport = make_transport(limits=httpx.Limits(max_connections=1))
    refusal = b"HTTP/1.1 413 Content Too Large\r\nContent-Length: 2\r\n\r\nno"
    async with reluctant_upstream(refusal) as url:
        before = open_files()
        response, raw = await asyncio.wait_for(send(transport, patient(large_upload(url, kind))), HANGING)
        await assert_only_the_upstream_holds_its_side(before)
    assert (response.status_code, raw) == (413, b"no")


async def _steady_upstream_exchange(transport, body, first=b"", last=OK, **options) -> float:
    """The time taken to send the body to an upstream reading it slowly but steadily, between those two answers."""

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(first)
        size = 0
        while size < LARGE:
            size += len(await reader.read(2**17))
            await asyncio.sleep(0.005)
        writer.write(last)

    async with upstream(handle, **options) as url:
        started = asyncio.get_running_loop().time()
        response, raw = await asyncio.wait_for(send(transport, patient(upload(url, body))), 10)
    assert (response.status_code, raw) == (200, b"ok")
    return asyncio.get_running_loop().time() - started


@pytest.mark.parametrize(
    ["first", "last"],
    [(b"", OK), (EARLY_HINTS, OK), (OK[:12], OK[12:])],
    ids=["silent", "interim", "half-a-head"],
)
async def test_a_streamed_body_read_slowly_is_not_cut(transport, first, last):
    """An answer started meanwhile does not start the wait for the rest: the body is still being sent."""
    assert await _steady_upstream_exchange(transport, _large_chunks(), first, last) > 1.5 * READ_TIMEOUT


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_does_not_cut_a_body_read_slowly(transport):
    """httpx does: it bounds the write of the whole body, which it holds as one chunk."""
    assert await _steady_upstream_exchange(transport, b"x" * LARGE) > 1.5 * READ_TIMEOUT


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_does_not_cut_a_body_read_slowly_over_tls(make_transport, tls):
    transport = make_transport(verify=False)
    assert await _steady_upstream_exchange(transport, b"x" * LARGE, ssl=tls) > 1.5 * READ_TIMEOUT


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_gives_a_whole_response_while_the_body_is_not_read(transport):
    """The body is given up after the read timeout, not the response that has started."""

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n")
        for _ in range(6):
            await asyncio.sleep(READ_TIMEOUT / 2)
            writer.write(b"x")
        await asyncio.Event().wait()

    async with upstream(handle) as url:
        _, raw = await asyncio.wait_for(send(transport, patient(large_upload(url, "bytes"))), HANGING)
    assert raw == b"xxxxxx"


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_sends_the_whole_body_again_when_a_kept_connection_was_closed(transport):
    bodies = []

    async def handle(reader, writer):
        first = not bodies
        while True:
            head = await reader.readuntil(b"\r\n\r\n")
            if first and bodies:  # reused: the connection closes under the request
                writer.close()
                break
            size = int(head.lower().partition(b"content-length: ")[2].split(b"\r\n")[0])
            bodies.append(await reader.readexactly(size))
            writer.write(OK)

    async with upstream(handle) as url:
        for body in (b"", b"x" * 2**18):
            request = httpx.Request("PUT", url, headers=[("host", "stub")], content=body)
            response, _ = await asyncio.wait_for(send(transport, patient(request)), HANGING)
            assert response.status_code == 200
    assert bodies == [b"", b"x" * 2**18]


@pytest.mark.parametrize("transport_type", [AIOHTTP])
async def test_aiohttp_bounds_the_wait_for_an_upstream_leaving_before_it_read_the_end(transport):
    """The body is written but for what aiohttp's buffer holds: the connection is not lost until the upstream reads."""
    written = asyncio.Event()

    async def fill():
        """Until the kernel takes no more."""
        while True:
            yield b"x" * 2**12
            (protocol,) = transport._session.connector._acquired
            for _ in range(5):
                if not protocol.transport.get_write_buffer_size():
                    break
                await asyncio.sleep(0.01)
            else:
                written.set()
                return

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        await written.wait()
        await asyncio.sleep(READ_TIMEOUT / 4)
        writer.write_eof()
        await asyncio.Event().wait()

    async with upstream(handle) as url:
        with pytest.raises(httpx.ReadTimeout):
            await asyncio.wait_for(send(transport, patient(upload(url, fill()))), HANGING)


async def test_aiohttp_bounds_the_write_of_the_end_of_a_body():
    """The last bytes (`0`) can be those the socket does not take."""
    from harp_apps.http_client.aiohttp_transport import _StreamedBody

    class Writer:
        async def write(self, chunk):
            pass

        async def write_eof(self):
            await asyncio.Event().wait()

    body = _StreamedBody(_chunks())
    body.read_timeout = 0.05
    writing = asyncio.ensure_future(body.write_with_length(Writer(), None))
    await asyncio.wait([writing], timeout=1)
    assert writing.done() and isinstance(writing.exception(), asyncio.TimeoutError)
