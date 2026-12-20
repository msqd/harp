import logging
import sys
from contextlib import suppress
from typing import cast

from harp import get_logger
from harp.config.builders.system import System

logger = get_logger(__name__)

#: The error code of a stream HARP resets (RFC 9113, section 7).
HTTP2_INTERNAL_ERROR = 0x2


async def _pop_resuming_once_drained(self, max_length: int) -> bytes:
    """hypercorn's ``StreamBuffer.pop``, resuming the producer once the buffer is drained below the low water mark,
    instead of on every pop: an empty pop, as with a client that opens no flow control window, resumed it, and the
    buffer of the response grew without bound. Reported upstream as https://github.com/pgjones/hypercorn/issues/390:
    this patch can go once a hypercorn release with its fix is pinned."""
    from hypercorn.protocol.h2 import BUFFER_LOW_WATER

    length = min(len(self.buffer), max_length)
    data = bytes(self.buffer[:length])
    del self.buffer[:length]
    if len(self.buffer) < BUFFER_LOW_WATER:
        await self._paused.set()
    if len(self.buffer) == 0:
        await self._is_empty.set()
    return data


def _resetting_cut_streams(stream_send):
    """hypercorn's ``H2Protocol.stream_send``, resetting a stream whose response ends before its body does (the app
    returned without the final message), instead of leaving it open with what is buffered for it."""
    from hypercorn.protocol import h2 as protocol  # its h2 library, not a dependency of ours
    from hypercorn.protocol.events import StreamClosed

    async def send(self, event):
        buffer = self.stream_buffers.get(event.stream_id) if isinstance(event, StreamClosed) else None
        if buffer is not None and not buffer.complete:
            with suppress(protocol.h2.exceptions.ProtocolError):  # the client reset it first
                self.connection.reset_stream(event.stream_id, error_code=HTTP2_INTERNAL_ERROR)
            # The buffer is emptied, not removed: the sending task may be flushing this stream, and removes the
            # buffer itself once it finds the stream closed.
            await buffer.close()
            with suppress(protocol.priority.MissingStreamError):
                self.priority.unblock(event.stream_id)  # woken by the closing of the stream below
            await self._flush()
        await stream_send(self, event)

    send.patched = True
    return send


def bound_http2_response_buffers():
    """An HTTP/2 response waits for its client like an HTTP/1.1 one, instead of piling up in memory, so that the send
    timeout cuts a client that does not read, and a response cut short resets its stream. Written for hypercorn 0.17,
    the version pinned."""
    from hypercorn.protocol.h2 import H2Protocol, StreamBuffer

    StreamBuffer.pop = _pop_resuming_once_drained
    if not getattr(H2Protocol.stream_send, "patched", False):
        H2Protocol.stream_send = _resetting_cut_streams(H2Protocol.stream_send)


class HypercornAdapter:
    def __init__(self, system: System):
        self.system = system

    def _create_hypercorn_config(self, binds):
        """
        Creates a hypercorn config object.

        :return: hypercorn config object
        """
        from hypercorn.config import Config

        config = Config()
        config.bind = [*map(str, binds)]
        config.accesslog = logging.getLogger("hypercorn.access")
        config.errorlog = logging.getLogger("hypercorn.error")
        return config

    async def serve(self):
        """
        Creates and serves the proxy using hypercorn.
        """
        from hypercorn.asyncio import serve
        from hypercorn.typing import Framework
        from hypercorn.utils import LifespanFailureError

        bound_http2_response_buffers()
        hypercorn_config = self._create_hypercorn_config(self.system.binds)
        logger.debug(f"🌎 {type(self).__name__}::serve({', '.join(hypercorn_config.bind)})")

        try:
            return await serve(cast(Framework, self.system.asgi_app), hypercorn_config, mode="asgi")
        except LifespanFailureError as exc:
            logger.exception(f"Server initiliation failed: {repr(exc.__cause__)}", exc_info=exc.__cause__)
            if type(exc.__cause__).__module__.startswith("asyncpg"):
                logger.error("Could not connect to underlying postgres storage backend, check your config.")
            sys.exit(-1)
