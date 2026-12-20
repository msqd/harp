"""A streamed response body crosses the ASGI bridge chunk by chunk, as it arrives."""

import asyncio
import logging

import pytest
from httpx import AsyncByteStream

from harp.asgi.bridge.responses import HttpResponseAsgiBridge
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
    bridge = HttpResponseAsgiBridge(response, stuck_send(events, after=2), send_timeout=0.1)
    loop = asyncio.get_running_loop()
    start = loop.time()

    await asyncio.wait_for(bridge.send(), timeout=2)

    assert 0.1 <= loop.time() - start < 1
    assert events == [("start", 200), ("produced", b"one"), ("sent", b"one", True), ("produced", b"two"), ("closed",)]


async def test_a_client_that_never_reads_the_headers_is_cut_after_the_send_timeout():
    events = []
    response = HttpResponse(b"")
    response.stream = ChunkedStream(b"one", events=events)

    await asyncio.wait_for(HttpResponseAsgiBridge(response, stuck_send(events, after=0), send_timeout=0.1).send(), 2)

    assert events == [("closed",)]


async def test_an_in_memory_body_is_cut_after_the_send_timeout():
    events = []
    bridge = HttpResponseAsgiBridge(HttpResponse(b"hello"), stuck_send(events, after=1), send_timeout=0.1)

    await asyncio.wait_for(bridge.send(), timeout=2)

    assert events == [("start", 200)]


@pytest.mark.parametrize(["min_send_rate", "cut"], [[10_000, False], [100_000, True]])
async def test_a_large_chunk_gets_the_time_it_takes_at_the_minimum_rate(min_send_rate, cut):
    # 0.1 s for any message, plus the time 4000 bytes take at the minimum rate: 0.5 s, or 0.14 s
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


async def test_a_send_timeout_is_logged_with_the_transaction(caplog):
    events = []
    response = HttpResponse(b"", headers={"x-request-id": "abc"})
    response.stream = ChunkedStream(b"one", events=events)

    with caplog.at_level(logging.WARNING):
        await HttpResponseAsgiBridge(response, stuck_send(events, after=0), send_timeout=0.1).send()

    (record,) = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert "abc" in record.getMessage()
