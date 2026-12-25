"""
What a connection of the aiohttp transport does with bytes its upstream has not taken, against a raw upstream reading as
the test says: on both event loops HARP runs on, over HTTP and TLS.
"""

import asyncio
import functools
import inspect
import socket
import ssl
import sys
import threading
import time
from contextlib import contextmanager, suppress

import aiohttp
import httpx
import pytest

from harp_apps.http_client import aiohttp_transport
from harp_apps.http_client.aiohttp_transport import AiohttpTransport
from harp_apps.http_client.tests.raw_server import OK
from harp_apps.http_client.tests.test_transport_conformance import (
    HANGING,
    READ_TIMEOUT,
    get,
    open_files,
    patient,
    send,
    tls,  # noqa: F401 (fixture)
    tls_certificate,  # noqa: F401 (fixture)
    upload,
    upstream,
)

REFUSAL = b"HTTP/1.1 413 Content Too Large\r\nContent-Length: 2\r\n\r\nno"
PART = 65536

only_on_linux = pytest.mark.skipif(sys.platform != "linux", reason="needs what the Linux kernel tells of a connection")


def _uvloop():
    return pytest.importorskip("uvloop").new_event_loop()


def on_both_loops(test):
    @pytest.mark.parametrize("new_loop", [asyncio.SelectorEventLoop, _uvloop], ids=["asyncio", "uvloop"])
    @functools.wraps(test)
    def run(new_loop, **fixtures):
        asyncio.run(test(**fixtures), loop_factory=new_loop)

    parameter = inspect.Parameter("new_loop", inspect.Parameter.KEYWORD_ONLY)
    signature = inspect.signature(test)
    run.__signature__ = signature.replace(parameters=[*signature.parameters.values(), parameter])
    return run


@pytest.fixture(params=["http", "https"])
def ssl_context(request):
    return request.getfixturevalue("tls") if request.param == "https" else None


def one_connection() -> AiohttpTransport:
    return AiohttpTransport(limits=httpx.Limits(max_connections=1), verify=False)


def pooled(transport):
    """The protocol of the connection kept alive."""
    ((connections),) = transport._session.connector._conns.values()
    ((protocol, _),) = connections
    return protocol


def kernel_room(protocol, size):
    protocol.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, size)


async def exchange(transport, request, limit=HANGING, read=READ_TIMEOUT):
    return await asyncio.wait_for(send(transport, patient(request, read=read)), limit)


def _length(head: bytes) -> int:
    return int(head.lower().partition(b"content-length: ")[2].split(b"\r\n")[0])


@contextmanager
def refusing_upstream(seen, ssl_context, reads_the_rest=False):
    """
    Answers 200 to a GET, and 413 to a POST before it reads the body, which it leaves unread for ever or reads then. It
    never answers a PUT.
    In a thread, on plain sockets: a stream of the event loop reads ahead of its handler. Each thread closes its own
    socket: closed under a thread still reading it, its number goes to another connection, whose bytes the thread takes.
    """
    sockets, threads, over = [], [], threading.Event()

    def serve(connection):
        methods, received = [], b""
        seen.append(methods)
        while True:
            while b"\r\n\r\n" not in received:
                if not (data := connection.recv(2**10)):
                    return
                received += data
            head, _, received = received.partition(b"\r\n\r\n")
            methods.append(head.split(b" ")[0])
            if methods[-1] == b"GET":
                connection.sendall(OK)
                continue
            if methods[-1] == b"PUT":
                return
            time.sleep(READ_TIMEOUT / 4)  # the transport has written all it can
            connection.sendall(REFUSAL)
            if not reads_the_rest:
                return
            time.sleep(READ_TIMEOUT / 4)
            left = _length(head + b"\r\n") - len(received)
            received = b""
            while left:
                if not (data := connection.recv(min(left, 2**16))):
                    return
                left -= len(data)

    def answer(connection):
        with suppress(OSError):  # the other side left, or the test is over
            if ssl_context:
                connection = ssl_context.wrap_socket(connection, server_side=True)
            sockets.append(connection)
            serve(connection)
        over.wait()  # what is left unread stays so until the end of the test
        connection.close()

    def start(target, *args):
        thread = threading.Thread(target=target, args=args, daemon=True)
        threads.append(thread)
        thread.start()

    def accept():
        with listener:
            while not over.is_set():
                with suppress(TimeoutError):
                    start(answer, listener.accept()[0])

    def shut_down(sock):
        with suppress(OSError):  # already closed by its thread
            sock.shutdown(socket.SHUT_RDWR)

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2**12)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(0.1)  # to see that the test is over: not every system wakes `accept` when told to shut down
    port = listener.getsockname()[1]
    start(accept)
    try:
        yield f"{'https' if ssl_context else 'http'}://127.0.0.1:{port}"
    finally:
        over.set()
        threads[0].join(HANGING)  # no more connections once it has ended
        for sock in sockets:
            shut_down(sock)
        for thread in threads:
            thread.join(HANGING)
        assert not any(thread.is_alive() for thread in threads)


#: For an exchange with `refusing_upstream`, which answers after a pause: longer on a busy machine.
patiently = functools.partial(exchange, limit=10, read=5 * READ_TIMEOUT)


# --- a connection holding unsent bytes is not reused -----------------------------------------------------------------


@only_on_linux
@pytest.mark.parametrize("room", [2**12, 2**19], ids=["unsent-by-harp", "unsent-by-the-kernel"])
@on_both_loops
async def test_a_connection_refused_with_bytes_left_to_send_is_not_reused(ssl_context, room):
    """Two parts: the last one is written without waiting for the upstream to take it."""
    transport, seen = one_connection(), []
    with refusing_upstream(seen, ssl_context) as url:
        await patiently(transport, get(url))
        kernel_room(pooled(transport), room)
        refused, _ = await patiently(transport, upload(url, b"x" * 2 * PART))
        assert seen == [[b"GET", b"POST"]]
        response, _ = await patiently(transport, get(url))
        await transport.aclose()
    assert (refused.status_code, response.status_code) == (413, 200)
    assert seen == [[b"GET", b"POST"], [b"GET"]]


@on_both_loops
async def test_what_harp_has_not_sent_is_enough_not_to_reuse_a_connection(monkeypatch):
    """Where the kernel tells nothing."""
    monkeypatch.setattr(aiohttp_transport._Sent, "of", lambda transport: None)
    transport, seen = one_connection(), []
    with refusing_upstream(seen, None) as url:
        await patiently(transport, get(url))
        kernel_room(pooled(transport), 2**12)
        await patiently(transport, upload(url, b"x" * 2 * PART))
        response, _ = await patiently(transport, get(url))
        await transport.aclose()
    assert (response.status_code, seen) == (200, [[b"GET", b"POST"], [b"GET"]])


@pytest.mark.parametrize("size", [2 * PART, 4 * PART, 6 * 2**20])
@on_both_loops
async def test_an_upstream_answering_before_it_reads_the_body_leaves_the_next_exchanges_whole(ssl_context, size):
    transport, seen = one_connection(), []
    with refusing_upstream(seen, ssl_context, reads_the_rest=True) as url:
        for _ in range(3):
            refused, body = await patiently(transport, upload(url, b"x" * size))
            assert (refused.status_code, body) == (413, b"no")
            response, body = await patiently(transport, get(url))
            assert (response.status_code, body) == (200, b"ok")
        await transport.aclose()
    assert {method for connection in seen for method in connection} == {b"GET", b"POST"}


@on_both_loops
async def test_a_connection_is_reused_after_ordinary_uploads(ssl_context):
    connections = []

    async def handle(reader, writer):
        connections.append(writer)
        while True:
            head = (await reader.readuntil(b"\r\n\r\n")).lower()
            if b"chunked" in head:
                while size := int(await reader.readuntil(b"\r\n"), 16):
                    await reader.readexactly(size + 2)
                await reader.readuntil(b"\r\n")
            elif b"content-length: " in head:
                await reader.readexactly(_length(head))
            writer.write(OK)

    async def streamed(parts):
        for _ in range(parts):
            yield b"x" * 5000

    transport = one_connection()
    async with upstream(handle, ssl=ssl_context) as url:
        for size in [0, 1, PART - 1, PART, 2 * PART, 3 * PART, 2**20 + 1, 5 * 2**20] * 3:
            await exchange(transport, upload(url, b"x" * size))
            await exchange(transport, get(url))
            await exchange(transport, upload(url, streamed(size // 5000 % 100)))
        await transport.aclose()
    assert len(connections) == 1


# --- every write is bounded ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [None, b"payload", b"x" * 4 * PART], ids=["no-body", "body", "large-body"])
@on_both_loops
async def test_a_request_on_a_connection_that_takes_no_more_is_a_timeout(ssl_context, body):
    """Whatever left the connection so: it is put in that state here, as it would not have been kept."""
    transport = one_connection()

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(OK)
        await asyncio.Event().wait()

    async with upstream(handle, ssl=ssl_context) as url:
        await exchange(transport, get(url))
        protocol = pooled(transport)
        while not protocol.writing_paused:
            protocol.transport.write(b"x" * 2**20)
            await asyncio.sleep(0.01)
        with pytest.raises(httpx.ReadTimeout):
            await exchange(transport, upload(url, body))
        response, _ = await exchange(transport, get(url))  # its slot is free
        await transport.aclose()
    assert response.status_code == 200


@pytest.mark.parametrize("body", [None, b"payload"], ids=["no-body", "body"])
@on_both_loops
async def test_the_wait_for_a_silent_upstream_is_the_read_timeout(ssl_context, body):
    """What the upstream took of the request does not make it longer."""

    async def handle(reader, writer):
        await asyncio.Event().wait()

    transport, timeout = one_connection(), 2 * READ_TIMEOUT
    async with upstream(handle, ssl=ssl_context) as url:
        started = asyncio.get_running_loop().time()
        with pytest.raises(httpx.ReadTimeout):
            await exchange(transport, upload(url, body), read=timeout)
        assert timeout <= asyncio.get_running_loop().time() - started < 1.75 * timeout
        await transport.aclose()


@on_both_loops
async def test_an_upstream_silent_during_the_tls_handshake_is_a_connect_timeout():
    async def handle(reader, writer):
        await asyncio.Event().wait()

    transport = one_connection()
    async with upstream(handle) as url:
        for _ in range(2):  # its slot is free
            request = patient(get(url.replace("http:", "https:")))
            request.extensions["timeout"]["connect"] = READ_TIMEOUT
            with pytest.raises(httpx.ConnectTimeout):
                await asyncio.wait_for(send(transport, request), HANGING)
        await transport.aclose()


@pytest.mark.parametrize(
    ["acknowledged", "timeouts"], [([5, 5], 1), ([5, 6, 6], 2), ([5, 6, 7, 7], 3)], ids=["nothing", "once", "twice"]
)
@on_both_loops
async def test_only_what_the_upstream_takes_makes_the_wait_longer(monkeypatch, acknowledged, timeouts):
    """Its system also acknowledges, with nothing taken, the probes sent to one that does not read."""
    left = list(acknowledged)

    def sent(transport):
        return aiohttp_transport._Sent(0, left.pop(0) if len(left) > 1 else left[0], 0)

    monkeypatch.setattr(aiohttp_transport._Sent, "of", sent)

    async def handle(reader, writer):
        await asyncio.Event().wait()

    transport, timeout = one_connection(), 2 * READ_TIMEOUT
    async with upstream(handle) as url:
        started = asyncio.get_running_loop().time()
        with pytest.raises(httpx.ReadTimeout):
            await exchange(transport, get(url), limit=10, read=timeout)
        waited = asyncio.get_running_loop().time() - started
        await transport.aclose()
    assert timeouts <= waited / timeout < timeouts + 1


@on_both_loops
async def test_a_connection_never_answered_is_closed_without_the_upstream(ssl_context):
    """Closed nicely over TLS, it would wait for the upstream to say goodbye."""
    transport = one_connection()
    with refusing_upstream([], ssl_context) as url:
        await exchange(transport, get(url))
        before = open_files()
        with pytest.raises(httpx.ReadTimeout):
            await exchange(transport, httpx.Request("PUT", url, content=b"payload"))
        await asyncio.sleep(READ_TIMEOUT / 4)
        assert open_files() == before - 1
        await transport.aclose()


@on_both_loops
async def test_nothing_is_told_of_a_closed_socket(ssl_context):
    async def handle(reader, writer):
        await reader.read()

    async with upstream(handle, ssl=ssl_context) as url:
        parsed = httpx.URL(url)
        context = ssl._create_unverified_context() if ssl_context else None
        _, writer = await asyncio.open_connection(parsed.host, parsed.port, ssl=context)
        transport = writer.transport
        transport.get_extra_info("socket")  # as aiohttp does when it connects: uvloop then keeps giving it
        writer.close()
        await writer.wait_closed()
        await asyncio.sleep(0.05)  # the socket is closed after the connection is lost
        assert aiohttp_transport._Sent.of(transport) is None


def test_nothing_is_told_without_a_transport():
    assert aiohttp_transport._Sent.of(None) is None


# --- an upstream that reads is waited for ----------------------------------------------------------------------------


#: Bytes of a body: more than an upstream's side holds unread (its kernel, TLS and stream buffers).
HELD = 2**20


def slow_upstream(rate, ssl_context, stop_after=None, size=None):
    """
    Reads a body steadily, that many bytes each read timeout, then answers. It stops for ever where asked.
    It does not pause in the last bytes: once its side holds them all, nothing shows that it reads, and it has a single
    read timeout to answer. It counts the `x` of the body, and is told its size where the request is chunked.
    """

    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        total = left = size or _length(head)
        stop_at = left - stop_after if stop_after else 0
        clock = asyncio.get_running_loop().time
        started = clock()
        while left > stop_at:
            left -= (await reader.read(min(left, 2**14))).count(b"x")
            if left > HELD:
                await asyncio.sleep(started + (total - left) * READ_TIMEOUT / rate - clock())
        if left:
            await asyncio.Event().wait()
        writer.write(OK)

    return upstream(handle, ssl=ssl_context)


@only_on_linux
@pytest.mark.parametrize("size", [4 * 2**20, 6 * 2**20], ids=["in-the-kernel", "larger"])
@on_both_loops
async def test_an_upstream_reading_slowly_is_not_cut(ssl_context, size):
    """
    The kernel takes megabytes ahead of the upstream, then says nothing until it has a large room again. Such a silence
    can near READ_TIMEOUT, and lasts as long as a busy machine stops the upstream: hence a longer timeout.
    """
    transport, timeout = one_connection(), 5 * READ_TIMEOUT
    async with slow_upstream(400_000, ssl_context) as url:
        started = asyncio.get_running_loop().time()
        response, _ = await exchange(transport, upload(url, b"x" * size), limit=20, read=timeout)
        assert asyncio.get_running_loop().time() - started > 1.25 * timeout
        await transport.aclose()
    assert response.status_code == 200


@pytest.mark.parametrize("streamed", [False, True], ids=["bytes", "one-chunk-of-a-stream"])
@on_both_loops
async def test_an_upstream_reading_slowly_over_tls_is_not_cut_where_the_kernel_tells_nothing(
    monkeypatch,
    tls,  # noqa: F811
    streamed,
):
    """
    The wait for the answer then starts once the body is written: over TLS, not before the upstream has taken most of
    it. Given whole, it would be encrypted and count as written at once.
    """
    monkeypatch.setattr(aiohttp_transport._Sent, "of", lambda transport: None)
    size = 24 * 2**20

    async def one_chunk():
        yield b"x" * size

    transport, timeout = one_connection(), 3 * READ_TIMEOUT
    async with slow_upstream(4_000_000, tls, size=size) as url:
        started = asyncio.get_running_loop().time()
        response, _ = await exchange(
            transport, upload(url, one_chunk() if streamed else b"x" * size), limit=20, read=timeout
        )
        assert asyncio.get_running_loop().time() - started > 1.5 * timeout
        await transport.aclose()
    assert response.status_code == 200


@pytest.mark.parametrize("size", [2 * 2**20, 20 * 2**20], ids=["in-the-kernel", "larger"])
@on_both_loops
async def test_an_upstream_that_stops_reading_is_a_timeout(ssl_context, size):
    transport, timeout = one_connection(), 5 * READ_TIMEOUT  # as long as the slow one's, for a busy machine
    async with slow_upstream(800_000, ssl_context, stop_after=1_000_000) as url:
        started = asyncio.get_running_loop().time()
        with pytest.raises(httpx.ReadTimeout):
            await exchange(transport, upload(url, b"x" * size), limit=20, read=timeout)
        read_for = 1_000_000 / 800_000 * READ_TIMEOUT
        assert asyncio.get_running_loop().time() - started < read_for + 2.5 * timeout
        await transport.aclose()


@pytest.mark.parametrize("size", [10, 8 * 2**20], ids=["small", "more-than-the-kernel-takes"])
@on_both_loops
async def test_a_client_slow_to_give_its_body_is_waited_for(ssl_context, size):
    async def chunks():
        for _ in range(3):
            yield b"x" * size
            await asyncio.sleep(1.5 * READ_TIMEOUT)

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        while part := int(await reader.readuntil(b"\r\n"), 16):
            await reader.readexactly(part + 2)
        writer.write(OK)

    transport = one_connection()
    async with upstream(handle, ssl=ssl_context) as url:
        response, _ = await exchange(transport, upload(url, chunks()))
        await transport.aclose()
    assert response.status_code == 200


# --- aiohttp makes the connections the transport relies on -----------------------------------------------------------


def test_an_aiohttp_that_cannot_take_our_connections_is_refused_at_startup(monkeypatch):
    create = aiohttp.BaseConnector.__init__

    def renamed(self, *args, **kwargs):
        create(self, *args, **kwargs)
        self._protocol_factory = self.__dict__.pop("_factory")

    monkeypatch.setattr(aiohttp.BaseConnector, "__init__", renamed)
    with pytest.raises(RuntimeError, match="aiohttp"):
        AiohttpTransport()


async def test_an_aiohttp_that_does_not_use_our_connections_is_refused_at_the_first_response(monkeypatch):
    create = aiohttp.TCPConnector._create_connection

    async def ignoring(self, *args, **kwargs):
        self._factory = functools.partial(aiohttp.client_proto.ResponseHandler, loop=asyncio.get_running_loop())
        return await create(self, *args, **kwargs)

    monkeypatch.setattr(aiohttp.TCPConnector, "_create_connection", ignoring)

    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(OK)

    transport = one_connection()
    async with upstream(handle) as url:
        with pytest.raises(RuntimeError, match="aiohttp"):
            await exchange(transport, get(url))
        await transport.aclose()
