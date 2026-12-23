import asyncio
from time import monotonic, time
from typing import AsyncIterator, Awaitable, Callable, Hashable, Optional

from httpx import AsyncByteStream, Response

from harp.http import RejectedRequest, UpstreamDisconnected
from harp.http.decompression import BoundedDecoder
from .budget import REQUEST_BODY_COPIES, RequestBodyBudget

REQUEST_TIMEOUT_STATUS_CODE = 408
PAYLOAD_TOO_LARGE_STATUS_CODE = 413
SERVICE_UNAVAILABLE_STATUS_CODE = 503

#: What a request refused for the memory budget is told to wait before retrying, in seconds.
RETRY_AFTER_SECONDS = "1"


class RequestBodyTooSlow(RejectedRequest):
    """Raised while reading a request body that arrives slower than the minimum rate."""

    def __init__(self):
        super().__init__("Request body too slow", status=REQUEST_TIMEOUT_STATUS_CODE)


class RequestBodyStalled(RejectedRequest):
    """Raised while reading a request body when the client stays silent for too long."""

    def __init__(self):
        super().__init__("Request body stalled", status=REQUEST_TIMEOUT_STATUS_CODE)


class RequestBodyTooLarge(RejectedRequest):
    """Raised while reading a request body, or before reading it, when it is larger than the endpoint accepts."""

    def __init__(self):
        super().__init__(
            "Request body too large", status=PAYLOAD_TOO_LARGE_STATUS_CODE, headers={"Connection": "close"}
        )


class MaxSizeStream(AsyncByteStream):
    """Passes a request body through, and raises :class:`RequestBodyTooLarge` as soon as it exceeds ``limit`` bytes."""

    def __init__(self, stream: AsyncByteStream, *, limit: int):
        self._stream = stream
        self._limit = limit

    async def __aiter__(self) -> AsyncIterator[bytes]:
        received = 0
        async for chunk in self._stream:
            received += len(chunk)
            if received > self._limit:
                raise RequestBodyTooLarge()
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()


class RequestBodyOverBudget(RejectedRequest):
    """Raised while reading a request body, or before reading it, when the bytes of request bodies held in memory would
    exceed the process-wide budget. The client may retry later."""

    def __init__(self):
        super().__init__(
            "Request body over memory budget",
            status=SERVICE_UNAVAILABLE_STATUS_CODE,
            headers={"Retry-After": RETRY_AFTER_SECONDS, "Connection": "close"},
        )


class BudgetStream(AsyncByteStream):
    """Passes a request body through, charging each chunk to ``budget`` (``copies`` times its size, the copies held in
    memory) before handing it on. Raises :class:`RequestBodyTooLarge` when the body would cost more than the whole
    budget, so could never fit, and :class:`RequestBodyOverBudget` when only what is left, or what is left of
    ``client``'s share, cannot pay for a chunk. :meth:`release` gives back all that was charged."""

    def __init__(
        self,
        stream: AsyncByteStream,
        *,
        budget: RequestBodyBudget,
        client: Hashable | None = None,
        copies: int = REQUEST_BODY_COPIES,
    ):
        self._stream = stream
        self._budget = budget
        self._client = client
        self._copies = copies
        self._charged = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._stream:
            cost = len(chunk) * self._copies
            if self._charged + cost > self._budget.limit:
                raise RequestBodyTooLarge()
            if not self._budget.charge(cost, client=self._client, held=self._charged):
                raise RequestBodyOverBudget()
            self._charged += cost
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()

    def release(self) -> None:
        """Give back to the budget all that this body was charged. Safe to call more than once."""
        self._budget.release(self._charged, client=self._client)
        self._charged = 0


class MinRateStream(AsyncByteStream):
    """Passes a request body through, and gives up on a client sending it too slowly or not at all.

    A client silent for ``idle_timeout`` seconds raises :class:`RequestBodyStalled`. Once ``grace_period`` seconds have
    elapsed, the body must also keep up with ``min_rate`` bytes per second, otherwise :class:`RequestBodyTooSlow` is
    raised, without waiting for the next chunk. A client sending faster gets ahead of the minimum rate by at most
    ``idle_timeout`` seconds: a fast start cannot pay for a trickle afterwards. A ``min_rate`` of zero disables the
    rate check. Only the request is concerned (see :class:`~harp.asgi.bridge.responses.HttpResponseAsgiBridge` for a
    response).
    """

    def __init__(self, stream: AsyncByteStream, *, min_rate: float, grace_period: float, idle_timeout: float):
        self._stream = stream
        self._min_rate = min_rate
        self._grace_period = grace_period
        self._idle_timeout = idle_timeout

    async def __aiter__(self) -> AsyncIterator[bytes]:
        start = monotonic()
        # Moment at which, should nothing more arrive, the body falls behind the minimum rate. Each chunk pushes it
        # further, never more than the idle timeout ahead of its arrival.
        paid_until = start
        chunks = aiter(self._stream)
        while True:
            now = monotonic()
            idle_deadline = now + self._idle_timeout
            deadline, error = idle_deadline, RequestBodyStalled
            if self._min_rate and (rate_deadline := max(start + self._grace_period, paid_until)) < idle_deadline:
                deadline, error = rate_deadline, RequestBodyTooSlow
            try:
                chunk = await asyncio.wait_for(anext(chunks), max(deadline - now, 0))
            except StopAsyncIteration:
                return
            except TimeoutError:
                raise error() from None
            if self._min_rate:
                paid_until = min(paid_until + len(chunk) / self._min_rate, monotonic() + self._idle_timeout)
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()


class UpstreamResponseStream(AsyncByteStream):
    """The body of an upstream response, decoded, read as it arrives. Closing it releases the upstream connection.

    Decoding expands at most a bounded step at a time, so a small compressed body cannot swell in memory.

    ``on_complete`` is called once the body has been read to its end without error.
    """

    def __init__(self, response: Response, *, on_complete: Optional[Callable[[], None]] = None):
        self._response = response
        self._on_complete = on_complete

    async def __aiter__(self) -> AsyncIterator[bytes]:
        if self._response.is_stream_consumed:  # already read whole by a filter
            async for chunk in self._response.aiter_bytes():
                yield chunk
        else:
            decoder = BoundedDecoder(self._response.headers.get("content-encoding"))
            async for raw in self._response.aiter_raw():
                for chunk in decoder.decode(raw):
                    yield chunk
            for chunk in decoder.flush():
                yield chunk
        if self._on_complete is not None:
            self._on_complete()

    async def aclose(self) -> None:
        await self._response.aclose()


class RecordingStream(AsyncByteStream):
    """Passes a body through as it arrives and keeps at most its first ``limit`` bytes.

    ``on_end`` is awaited once, when the body is over: with ``None`` once it was read to the end or abandoned (see
    :attr:`abandoned`), with the exception that interrupted it otherwise. When ``on_end`` returns true for an error,
    the error is replaced by :class:`UpstreamDisconnected` (the upstream broke the body and the transaction is
    recorded), otherwise it propagates as it is. The memory held is the recorded prefix, never
    the whole body.
    """

    def __init__(
        self,
        stream: AsyncByteStream,
        *,
        limit: int,
        on_end: Callable[["RecordingStream", Optional[Exception]], Awaitable[Optional[bool]]],
    ):
        self._stream = stream
        self._limit = limit
        self._on_end = on_end
        self._recorded = bytearray()
        self._size = 0
        self._exhausted = False
        self._ended = False
        self._first_byte_at: Optional[float] = None

    @property
    def first_byte_at(self) -> Optional[float]:
        """Timestamp at which the first byte of the body went out to the reader, or ``None`` if none did."""
        return self._first_byte_at

    @property
    def recorded(self) -> bytes:
        """The first ``limit`` bytes of the body read so far."""
        return bytes(self._recorded)

    @property
    def abandoned(self) -> bool:
        """Whether whoever read the body stopped before its end: the client went away."""
        return not self._exhausted

    @property
    def truncated(self) -> bool:
        """Whether more of the body was read than was recorded."""
        return self._size > self._limit

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for chunk in self._stream:
                self._record(chunk)
                if chunk and self._first_byte_at is None:
                    self._first_byte_at = time()
                yield chunk
            self._exhausted = True
        except Exception as exc:
            if await self._end(exc):
                raise UpstreamDisconnected(str(exc)) from exc
            raise
        finally:
            await self._end(None)

    async def aclose(self) -> None:
        try:
            await self._stream.aclose()
        finally:
            await self._end(None)

    def _record(self, chunk: bytes) -> None:
        self._size += len(chunk)
        room = self._limit - len(self._recorded)
        if room > 0:
            self._recorded += chunk[:room]

    async def _end(self, error: Optional[Exception]) -> Optional[bool]:
        if self._ended:
            return None
        self._ended = True
        return await self._on_end(self, error)
