"""A streamed response body crosses the ASGI bridge chunk by chunk, as it arrives."""

import asyncio
import logging

import pytest
from httpx import AsyncByteStream
from multidict import CIMultiDict

from harp.asgi.bridge.responses import (
    KERNEL_SEND_BUFFER_ALLOWANCE,
    MAX_SEND_SLICE,
    SERVER_BUFFERED_BYTES,
    HttpResponseAsgiBridge,
)
from harp.http import HttpResponse


class ChunkedStream(AsyncByteStream):
    def __init__(self, *chunks: bytes, events: list):
        self.chunks = chunks
        self.events = events

    async def __aiter__(self):
        for chunk in self.chunks:
            self.events.append(("produced", chunk))
            yield chunk

    async def aclose(self):
        self.events.append(("closed",))


def recording_send(events: list):
    async def send(message):
        if message["type"] == "http.response.body":
            events.append(("sent", message["body"], message.get("more_body", False)))
        else:
            events.append(("start", message["status"]))

    return send


async def test_each_chunk_is_sent_before_the_next_one_is_read():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"one", b"two", events=events)

    await HttpResponseAsgiBridge(response, recording_send(events)).send()

    assert events == [
        ("start", 200),
        ("produced", b"one"),
        ("sent", b"one", True),
        ("produced", b"two"),
        ("sent", b"two", True),
        ("sent", b"", False),
        ("closed",),
    ]


async def test_the_stream_is_closed_when_the_client_goes_away():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"one", b"two", events=events)

    async def send(message):
        if message["type"] == "http.response.body":
            raise OSError("client disconnected")

    try:
        await HttpResponseAsgiBridge(response, send).send()
    except OSError:
        pass

    assert events[-1] == ("closed",)


async def test_the_stream_is_closed_when_the_client_is_gone_before_the_headers():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"one", events=events)

    async def send(message):
        raise OSError("client disconnected")

    try:
        await HttpResponseAsgiBridge(response, send).send()
    except OSError:
        pass

    assert events == [("closed",)]


async def test_an_in_memory_body_is_sent_in_one_message():
    events = []
    await HttpResponseAsgiBridge(HttpResponse(b"hello"), recording_send(events)).send()

    assert events == [("start", 200), ("sent", b"hello", False)]


async def test_a_client_gone_mid_body_interrupts_the_read_and_closes_the_stream():
    events = []
    never = asyncio.Event()

    class StalledStream(ChunkedStream):
        async def __aiter__(self):
            yield b"one"
            try:
                await never.wait()
            finally:
                self.events.append(("interrupted",))
            yield b"two"

    response = HttpResponse(b"")
    response.stream = StalledStream(events=events)

    async def receive():
        return {"type": "http.disconnect"}

    await asyncio.wait_for(HttpResponseAsgiBridge(response, recording_send(events), receive).send(), timeout=1)

    assert ("interrupted",) in events
    assert events[-1] == ("closed",)
    assert ("sent", b"", False) not in events


def stuck_send(events: list, *, after: int):
    """A client that accepts ``after`` messages, then never reads again."""
    accepted = recording_send(events)
    count = 0

    async def send(message):
        nonlocal count
        if count >= after:
            await asyncio.Event().wait()
        count += 1
        await accepted(message)

    return send


async def test_a_client_that_stops_reading_is_cut_after_the_send_timeout_and_the_stream_is_closed():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"one", b"two", events=events)
    bridge = HttpResponseAsgiBridge(response, stuck_send(events, after=2), send_timeout=0.1, min_send_rate=0)
    loop = asyncio.get_running_loop()
    start = loop.time()

    await asyncio.wait_for(bridge.send(), timeout=2)

    assert 0.1 <= loop.time() - start < 1
    assert events == [("start", 200), ("produced", b"one"), ("sent", b"one", True), ("produced", b"two"), ("closed",)]


async def test_a_client_that_never_reads_the_headers_is_cut_after_the_send_timeout():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"one", events=events)

    bridge = HttpResponseAsgiBridge(response, stuck_send(events, after=0), send_timeout=0.1, min_send_rate=0)
    await asyncio.wait_for(bridge.send(), 2)

    assert events == [("closed",)]


async def test_an_in_memory_body_is_cut_after_the_send_timeout():
    events = []
    bridge = HttpResponseAsgiBridge(
        HttpResponse(b"hello"), stuck_send(events, after=1), send_timeout=0.1, min_send_rate=0
    )

    await asyncio.wait_for(bridge.send(), timeout=2)

    assert events == [("start", 200)]


AHEAD = SERVER_BUFFERED_BYTES + KERNEL_SEND_BUFFER_ALLOWANCE


@pytest.mark.parametrize(["min_send_rate", "cut"], [[AHEAD * 2, False], [AHEAD * 20, True]])
async def test_a_message_gets_the_time_its_body_and_the_buffers_ahead_of_it_take_at_the_minimum_rate(
    min_send_rate, cut
):
    # 0.1 s for any message, plus the time 4000 bytes and what the server and the kernel may hold take at the minimum
    # rate: about 0.6 s, or 0.15 s, against a client taking 0.3 s
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"x" * 4000, events=events)
    accepted = recording_send(events)

    async def slow_send(message):
        if message["type"] == "http.response.body" and message["body"]:
            await asyncio.sleep(0.3)
        await accepted(message)

    bridge = HttpResponseAsgiBridge(response, slow_send, send_timeout=0.1, min_send_rate=min_send_rate)
    await asyncio.wait_for(bridge.send(), timeout=2)

    assert (("sent", b"", False) in events) is not cut
    assert events[-1] == ("closed",)


@pytest.mark.parametrize("min_send_rate", [8 * 1024 * 1024, 16 * 1024 * 1024])
async def test_a_message_gets_the_time_a_mebibyte_of_kernel_send_buffer_takes_at_the_minimum_rate(min_send_rate):
    # the kernel may hold up to 1 MiB ahead of the server's buffers and wake the server only once part of it is
    # drained: a client reading at the minimum rate is given that time too
    events = []
    bridge = HttpResponseAsgiBridge(
        HttpResponse(b"x" * 1000), stuck_send(events, after=1), send_timeout=0.05, min_send_rate=min_send_rate
    )
    loop = asyncio.get_running_loop()
    start = loop.time()

    await asyncio.wait_for(bridge.send(), timeout=5)

    allowed = 0.05 + (1000 + SERVER_BUFFERED_BYTES + 1024 * 1024) / min_send_rate
    assert allowed <= loop.time() - start < allowed + 0.1


def _body_of(events) -> bytes:
    return b"".join(event[1] for event in events if event[0] == "sent")


async def test_an_in_memory_body_is_sent_in_slices_of_64_kib():
    # small slices cost CPU per byte on fast downloads, large ones lengthen the cut of a client that does not read
    events = []
    body = bytes(range(256)) * 1000  # 256000 bytes

    await HttpResponseAsgiBridge(HttpResponse(body), recording_send(events)).send()

    sent = [event for event in events if event[0] == "sent"]
    assert [len(chunk) for _, chunk, _ in sent] == [65536, 65536, 65536, 59392]
    assert [more for _, _, more in sent] == [True, True, True, False]
    assert _body_of(events) == body


async def test_a_large_streamed_chunk_is_sent_in_bounded_slices():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"a" * (MAX_SEND_SLICE + 1), b"b", events=events)

    await HttpResponseAsgiBridge(response, recording_send(events)).send()

    sent = [event[1:] for event in events if event[0] == "sent"]
    assert sent == [(b"a" * MAX_SEND_SLICE, True), (b"a", True), (b"b", True), (b"", False)]


def _never_reads_the_body(events: list):
    accepted = recording_send(events)

    async def send(message):
        if message["type"] == "http.response.body":
            await asyncio.Event().wait()
        await accepted(message)

    return send


@pytest.mark.parametrize("size", [64 * 1024, 32 * 1024 * 1024])
@pytest.mark.parametrize("streamed", [False, True], ids=["in-memory", "streamed"])
async def test_a_client_that_never_reads_is_cut_in_a_time_independent_of_the_body_size(size, streamed):
    # a cached body comes as one in-memory body or one large chunk: both are sliced
    events = []
    response = HttpResponse(b"x" * size)
    if streamed:
        response = HttpResponse(b"")
        response.stream = ChunkedStream(b"x" * size, events=events)
    rate = 8 * 1024 * 1024
    bridge = HttpResponseAsgiBridge(response, _never_reads_the_body(events), send_timeout=0.1, min_send_rate=rate)
    loop = asyncio.get_running_loop()
    start = loop.time()

    await asyncio.wait_for(bridge.send(), timeout=5)

    assert loop.time() - start < 0.1 + (MAX_SEND_SLICE + AHEAD) / rate + 0.5


async def test_a_send_timeout_is_logged_with_the_transaction(caplog):
    events = []
    response = HttpResponse(b"", headers={"x-request-id": "abc"})
    response.stream = ChunkedStream(b"one", events=events)

    with caplog.at_level(logging.WARNING):
        await HttpResponseAsgiBridge(response, stuck_send(events, after=0), send_timeout=0.1, min_send_rate=0).send()

    (record,) = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert "abc" in record.getMessage()


async def test_a_repeated_header_is_sent_line_by_line_then_reads_joined_and_read_only():
    lines = [("vary", "Origin"), ("x-one", "one"), ("vary", "Accept")]
    response = HttpResponse(b"", headers=CIMultiDict(lines))
    sent = []

    async def send(message):
        sent.append(message)

    await HttpResponseAsgiBridge(response, send).send()

    assert list(sent[0]["headers"]) == [(name.encode(), value.encode()) for name, value in lines]
    assert response.headers["vary"] == response.headers.getone("vary") == "Origin, Accept"
    assert response.headers.get("vary") == "Origin, Accept"
    assert response.headers.get("x-none", "default") == "default"
    assert list(response.headers.items()) == [("vary", "Origin, Accept"), ("x-one", "one")]
    assert response.headers.multi_items() == lines
    assert HttpResponse(b"", headers=response.headers).headers.multi_items() == lines
    with pytest.raises(TypeError):
        response.headers["vary"] = "Cookie"
