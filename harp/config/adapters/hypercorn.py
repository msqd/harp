import asyncio
import logging
import signal
import socket
import struct
import sys
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import cast

from hypercorn.events import Closed

from harp import get_logger
from harp.asgi.bridge.responses import send_deadline
from harp.lifecycle import STATE
from harp.config.builders.system import System, send_limits
from harp_apps.http_server.settings import HttpServerSettings

logger = get_logger(__name__)

#: Longest ``x-request-id`` a client may send for it to be logged.
MAX_CLIENT_REQUEST_ID_LENGTH = 128


def _usable_client_request_id(value: str | None) -> str | None:
    """The client's ``x-request-id`` when it is safe to log: 1 to 128 printable ASCII characters, else nothing."""
    if value and len(value) <= MAX_CLIENT_REQUEST_ID_LENGTH and all(" " <= char <= "~" for char in value):
        return value
    return None


#: Longest ``user-agent`` logged, the rest is cut.
MAX_USER_AGENT_LENGTH = 256


def _loggable_user_agent(value: str | None) -> str | None:
    """The client's ``user-agent`` cut to 256 characters, anything not printable replaced by ``?``."""
    if not value:
        return None
    return "".join(char if " " <= char <= "~" or char > "\x9f" else "?" for char in value[:MAX_USER_AGENT_LENGTH])


class StructuredAccessLog(logging.Logger):
    """
    Stands for hypercorn's access logger: hypercorn hands it a format and the atoms of the request, this one logs the
    atoms as fields instead (``transaction`` is the ``x-request-id`` of the response, HARP's transaction id).
    """

    def __init__(self, target: logging.Logger):
        super().__init__(target.name)
        self._target = target

    def info(self, msg, *args, **kwargs):
        (atoms,) = args
        fields = {
            "method": atoms["m"],
            "path": atoms["U"],
            "status": int(atoms["s"]) if atoms["s"].isdigit() else None,
            "duration_ms": round(int(atoms["D"]) / 1000, 2),
        }
        if client := atoms.get("h"):
            fields["client"] = client.rpartition(":")[0] or client
        if user_agent := _loggable_user_agent(atoms.get("{user-agent}i")):
            fields["user_agent"] = user_agent
        if transaction := atoms.get("{x-request-id}o"):
            fields["transaction"] = transaction
        if client_request_id := _usable_client_request_id(atoms.get("{x-request-id}i")):
            fields["client_request_id"] = client_request_id
        self._target.info("access", extra=fields)


#: The error code of a stream HARP resets (RFC 9113, section 7).
HTTP2_INTERNAL_ERROR = 0x2

#: The hypercorn config attribute holding the seconds a client is given to take what the server still holds for it
#: once nothing more is sent: what a part of a response is given, without the part.
DRAIN_TIMEOUT = "harp_drain_timeout"


def _is_closed(writer: asyncio.StreamWriter) -> bool:
    """Whether asyncio closed the connection's socket: once the client took what was held for it, or once reset."""
    return writer.get_extra_info("socket").fileno() == -1


def _reset(writer: asyncio.StreamWriter):
    """Drops what is held for the client and resets the connection (a no-op once it is closed): the socket and what the
    kernel buffers for it are released at once, instead of once the client takes them."""
    if _is_closed(writer):
        return
    sock = writer.get_extra_info("socket")
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    writer.transport.abort()


class ConnectionReset(Closed):
    """Closes the connection resetting it, see :func:`_reset`. A server that does not know it just closes it."""


def _resetting_when_asked(protocol_send):
    """hypercorn's ``TCPServer.protocol_send``, resetting the connection before it closes it when a protocol asks."""

    async def send(self, event):
        if isinstance(event, ConnectionReset):
            _reset(self.writer)
        await protocol_send(self, event)

    send.patched = True
    return send


#: The ``TCPServer`` attribute holding the timer that resets its connection once the drain timeout passes.
DRAIN_TIMER = "harp_drain_timer"


def _resetting_once_drain_times_out(close):
    """A ``TCPServer`` closing method, resetting the connection when what it still holds for the client is not taken
    within the drain timeout: asyncio closes a socket only once its write buffer is drained, and a client that reads
    nothing would hold it forever. The connection gets one timer whichever closing methods run, cancelled once it is
    closed: a pending timer would keep the connection's objects until the drain timeout."""

    async def close_within_drain_timeout(self):
        drain_timeout = getattr(self.config, DRAIN_TIMEOUT, None)
        timer = getattr(self, DRAIN_TIMER, None)
        if drain_timeout is not None and timer is None and self.writer.transport.get_write_buffer_size():
            timer = asyncio.get_running_loop().call_later(drain_timeout, _reset, self.writer)
            setattr(self, DRAIN_TIMER, timer)
        await close(self)
        if timer is not None and _is_closed(self.writer):
            timer.cancel()

    close_within_drain_timeout.patched = True
    return close_within_drain_timeout


def _resetting_cut_http1_responses(stream_send):
    """hypercorn's ``H11Protocol.stream_send``, resetting the connection when a response ends before its body does (the
    app returned without the final message), instead of waiting for the client to take what is buffered for it."""
    from hypercorn.protocol import h11 as protocol  # its h11 library, not a dependency of ours
    from hypercorn.protocol.events import StreamClosed

    async def send(self, event):
        if isinstance(event, StreamClosed) and self.connection.our_state is protocol.h11.SEND_BODY:
            await self.send(ConnectionReset())
        await stream_send(self, event)

    send.patched = True
    return send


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
            try:  # the reset waits behind what the connection holds for the client, as a part of a response would
                async with asyncio.timeout(getattr(self.config, DRAIN_TIMEOUT, None)):
                    await self._flush()
            except TimeoutError:
                await self.send(ConnectionReset())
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


def release_stalled_connections():
    """A connection whose client reads nothing is released instead of held until it reads again: reset at once when its
    HTTP/1.1 response is cut, else once what the server holds for the client has waited for the drain timeout (closing
    it, or resetting a cut HTTP/2 stream). Written for hypercorn 0.17, the version pinned."""
    from hypercorn.asyncio.tcp_server import TCPServer
    from hypercorn.protocol.h11 import H11Protocol

    if not getattr(TCPServer.protocol_send, "patched", False):
        TCPServer.protocol_send = _resetting_when_asked(TCPServer.protocol_send)
        TCPServer._close = _resetting_once_drain_times_out(TCPServer._close)
        TCPServer._initiate_server_close = _resetting_once_drain_times_out(TCPServer._initiate_server_close)
    if not getattr(H11Protocol.stream_send, "patched", False):
        H11Protocol.stream_send = _resetting_cut_http1_responses(H11Protocol.stream_send)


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
        config.accesslog = StructuredAccessLog(logging.getLogger("hypercorn.access"))
        config.errorlog = logging.getLogger("hypercorn.error")
        # The limits apply to every bound port. Without the application (``--disable http_server``), its defaults do.
        server = self.system.config.get("http_server") or HttpServerSettings()
        config.h2_max_concurrent_streams = server.http2_max_concurrent_streams
        config.backlog = server.backlog
        return config

    @staticmethod
    def _signal_shutdown_trigger() -> Callable[[], Awaitable]:
        """Waits for SIGINT or SIGTERM, like hypercorn does when it is not given a trigger."""
        loop = asyncio.get_running_loop()
        event = asyncio.Event()

        for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            if not hasattr(signal, name):
                continue
            try:
                loop.add_signal_handler(getattr(signal, name), event.set)
            except NotImplementedError:  # windows
                signal.signal(getattr(signal, name), lambda *_: loop.call_soon_threadsafe(event.set))

        return event.wait

    async def serve(self, shutdown_trigger: Callable[[], Awaitable] | None = None):
        """
        Creates and serves the proxy using hypercorn. ``harp_state`` becomes ``up`` once the sockets are bound, and
        ``teardown`` when the shutdown starts.
        """
        from hypercorn.asyncio import serve
        from hypercorn.typing import Framework
        from hypercorn.utils import LifespanFailureError

        bound_http2_response_buffers()
        release_stalled_connections()
        hypercorn_config = self._create_hypercorn_config(self.system.binds)
        setattr(hypercorn_config, DRAIN_TIMEOUT, send_deadline(0, **send_limits(self.system.config)))
        logger.debug("🌎 serve", adapter=type(self).__name__, bind=list(hypercorn_config.bind))

        create_sockets = hypercorn_config.create_sockets
        trigger = shutdown_trigger or self._signal_shutdown_trigger()
        bound = False

        def bind():
            nonlocal bound
            sockets = create_sockets()
            bound = True
            STATE.state("up")
            return sockets

        async def shutdown():
            await trigger()
            STATE.state("teardown")

        hypercorn_config.create_sockets = bind

        try:
            return await serve(
                cast(Framework, self.system.asgi_app), hypercorn_config, mode="asgi", shutdown_trigger=shutdown
            )
        except LifespanFailureError as exc:
            logger.exception("Server initiliation failed", cause=repr(exc.__cause__), exc_info=exc.__cause__)
            if type(exc.__cause__).__module__.startswith("asyncpg"):
                logger.error("Could not connect to underlying postgres storage backend, check your config.")
            sys.exit(-1)
        finally:
            if bound:
                STATE.state("teardown")
