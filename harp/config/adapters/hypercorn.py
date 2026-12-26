import asyncio
import logging
import signal
import socket
import struct
import sys
import traceback
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import cast

from hypercorn.config import Config
from hypercorn.events import Closed, Updated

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


def _loggable(value: str) -> str:
    """A path or a method, the characters that are not printable escaped: the console formats write some as they are."""
    return "".join(char if char.isprintable() else char.encode("unicode_escape").decode() for char in value)


class AccessLogger(Config.logger_class):
    """hypercorn's logger, without the query string: HARP does not log it, and hypercorn fails to decode some, an
    exception that cancels every request of the connection."""

    def atoms(self, request, response, request_time):
        return super().atoms({**request, "query_string": b""}, response, request_time)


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
            "method": _loggable(atoms["m"]),
            "path": _loggable(atoms["U"]),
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


class AnsweredEarly(Closed):
    """Ends the connection once the client has the answer to a request it is still sending: closed at once, the socket
    would be reset by what the client sends, and the answer lost with it."""


def _ending_as_asked(protocol_send):
    """hypercorn's ``TCPServer.protocol_send``, resetting the connection before it closes it when a protocol asks, or
    ending only what the server sends: the client is told, and has until the keep-alive timeout to stop sending.

    A request cancelled with its connection still answers ``500``, then the connection is idle: its timer, which cannot
    start any more, is not needed, since hypercorn closes the connection once all its requests have ended.

    The protocol is told of any end of the connection, a client the network lost (a timeout, no route) included, where
    hypercorn only expects a client that left."""

    async def send(self, event):
        if isinstance(event, ConnectionReset):
            _reset(self.writer)
        elif isinstance(event, AnsweredEarly):
            with suppress(NotImplementedError, OSError, RuntimeError):  # TLS, or a client already gone: just closed
                self.writer.write_eof()
                event = Updated(idle=True)
        try:
            await protocol_send(self, event)
        except RuntimeError:  # the task group of the connection is shutting down
            if not (isinstance(event, Updated) and asyncio.current_task().cancelling()):
                raise
        except OSError:
            event = Closed()
        if isinstance(event, Closed):
            await self.protocol.handle(Closed())

    send.patched = True
    return send


#: The ``TCPServer`` attribute holding the timer that resets its connection once the drain timeout passes.
DRAIN_TIMER = "harp_drain_timer"


def _resetting_once_drain_times_out(close):
    """A ``TCPServer`` closing method, resetting the connection when what it still holds for the client is not taken
    within the drain timeout: asyncio closes a socket only once its write buffer is drained, and a client that reads
    nothing would hold it forever. The connection gets one timer whichever closing methods run, cancelled once it is
    closed: a pending timer would keep the connection's objects until the drain timeout.

    What a client already gone makes the closing fail on is no error: the socket is released all the same."""

    async def close_within_drain_timeout(self):
        drain_timeout = getattr(self.config, DRAIN_TIMEOUT, None)
        timer = getattr(self, DRAIN_TIMER, None)
        if drain_timeout is not None and timer is None and self.writer.transport.get_write_buffer_size():
            timer = asyncio.get_running_loop().call_later(drain_timeout, _reset, self.writer)
            setattr(self, DRAIN_TIMER, timer)
        with suppress(OSError):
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


#: The ``H11Protocol`` attribute telling that the connection only waits for its client to stop sending.
ANSWERED_EARLY = "harp_answered_early"


def _lingering_after_early_answers(stream_send):
    """hypercorn's ``H11Protocol.stream_send``, ending the connection without losing the answer when the client is still
    sending the body of the request answered, see :class:`AnsweredEarly`."""
    from hypercorn.protocol import h11 as protocol  # its h11 library, not a dependency of ours
    from hypercorn.protocol.events import StreamClosed

    async def send(self, event):
        if (
            isinstance(event, StreamClosed)
            and self.connection.their_state is protocol.h11.SEND_BODY
            and self.connection.our_state in (protocol.h11.DONE, protocol.h11.MUST_CLOSE)
        ):
            setattr(self, ANSWERED_EARLY, True)
            await self._close_stream()
            await self.send(AnsweredEarly())
        else:
            await stream_send(self, event)

    send.patched = True
    return send


def _discarding_after_early_answers(handle):
    """hypercorn's ``H11Protocol.handle``, dropping what a client still sends once its connection only waits for it to
    stop, see :func:`_lingering_after_early_answers`."""

    async def discard(self, event):
        if not getattr(self, ANSWERED_EARLY, False):
            await handle(self, event)

    discard.patched = True
    return discard


def _reading_no_further_request_once_closed(handle):
    """hypercorn's ``H11Protocol.handle``, releasing the task reading the connection once it is closed: with another
    request already received, or an upgrade, that task waits for the current response to be complete, and a response cut
    short never is."""
    from hypercorn.protocol import h11 as protocol  # its h11 library, not a dependency of ours

    paused = (protocol.h11.DONE, protocol.h11.SWITCHED_PROTOCOL)

    async def release(self, event):
        await handle(self, event)
        if isinstance(event, Closed) and self.connection.their_state in paused:
            self.connection = protocol.H11WSConnection(self.connection)  # still sends, reads no request
            await self.can_read.set()

    release.patched = True
    return release


#: The messages telling an application that its client left.
CLIENT_LEFT = ("http.disconnect", "websocket.disconnect")


class RequestMessages:
    """What the server tells an application about its request: the parts of the body, then that the client left.

    ``limit`` messages wait for an application that does not read them, then the task reading the connection waits too.
    It never does once nobody will read: what is left of the body is dropped, its end included, so that an application
    reading it nonetheless is told that the client left, never handed a body cut short as a complete one."""

    def __init__(self, limit: int):
        self._limit = limit
        self._messages: deque = deque()
        self._dropping = False
        self._readable = asyncio.Event()
        self._writable = asyncio.Event()

    def drop_the_rest(self):
        self._dropping = True
        self._writable.set()

    async def put(self, message):
        if message["type"] in CLIENT_LEFT:
            self.drop_the_rest()
        else:
            while len(self._messages) >= self._limit and not self._dropping:
                self._writable.clear()
                await self._writable.wait()
            if self._dropping:
                return
        self._messages.append(message)
        self._readable.set()

    async def get(self):
        while not self._messages:
            self._readable.clear()
            await self._readable.wait()
        if self._messages[0]["type"] in CLIENT_LEFT:
            return self._messages[0]  # as many times as it is asked for
        self._writable.set()
        return self._messages.popleft()


def _never_waiting_for_unread_bodies(spawn_app):
    """hypercorn's ``TaskGroup.spawn_app``, handing the application its messages through :class:`RequestMessages`. With
    hypercorn's own queue, the task reading the connection waits forever for an application that answered without reading
    the body, and that application for room in the queue to be told that the client left.

    The rest of the body is dropped from the start of the response: HARP reads a request before it answers it, and a
    client may take the response only once it has sent everything, or need the server to read the windows it opens."""

    async def spawn(self, app, config, scope, send):
        messages = RequestMessages(config.max_app_queue_size)

        async def run(scope, _receive, send, *spawners):
            async def send_dropping_the_rest(message):
                if message["type"] == "http.response.start":
                    messages.drop_the_rest()
                await send(message)

            await app(scope, messages.get, send_dropping_the_rest, *spawners)

        await spawn_app(self, run, config, scope, send)
        return messages.put

    spawn.patched = True
    return spawn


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


async def _refuse_stream(self, stream_id: int):
    """Answers ``400`` to a request hypercorn's ``H2Protocol`` failed to handle, and forgets the stream it was opening
    for it. The answer does not go through the stream: what waits for the connection's sending task could block the
    task reading the connection."""
    from hypercorn.protocol import h2 as protocol  # its h2 library, not a dependency of ours

    self.streams.pop(stream_id, None)
    if self.stream_buffers.pop(stream_id, None) is not None:
        with suppress(protocol.priority.MissingStreamError):
            self.priority.remove_stream(stream_id)
    with suppress(protocol.h2.exceptions.ProtocolError):  # already answered or reset
        self.connection.send_headers(
            stream_id,
            [(b":status", b"400"), (b"content-length", b"0"), *self.config.response_headers("h2")],
            end_stream=True,
        )
    await self._flush()
    await self.send(Updated(idle=self.idle))  # else the keep-alive timeout of a connection left idle never starts


def _failing_one_stream_at_a_time(handle_events):
    """hypercorn's ``H2Protocol._handle_events``, where what the server fails to handle costs the client that request,
    instead of an exception that cancels every request of the connection: a path, method or header it cannot decode, a
    ``CONNECT`` without a path, body received once the response is complete.

    Priorities are ignored, as RFC 9113 (section 5.3) lets a server do: HARP serves the streams of a connection equally,
    and hypercorn keeps a bounded number of them, ever, and walks them recursively."""
    from hypercorn.protocol import h2 as protocol  # its h2 library, not a dependency of ours

    events_of = protocol.h2.events

    async def handle(self, events):
        for event in events:
            if self.closed:
                return
            if isinstance(event, events_of.PriorityUpdated):
                continue
            if isinstance(event, events_of.DataReceived) and event.stream_id not in self.streams:
                self.connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                continue
            # A stream answered before its client reset it left the connection idle already.
            may_be_idle = isinstance(event, events_of.RequestReceived) or (
                isinstance(event, events_of.StreamReset) and event.stream_id in self.streams
            )
            try:
                await handle_events(self, [event])
                if may_be_idle and self.idle:  # the application of a stream reset, or refused, may never say it ended
                    await self.send(Updated(idle=True))
            except Exception as exc:
                if not isinstance(event, events_of.RequestReceived):
                    raise
                # Not the message of the exception: it can hold the path.
                logger.warning("HTTP/2 request refused, it cannot be handled.", error=type(exc).__name__)
                await _refuse_stream(self, event.stream_id)
        await self._flush()

    handle.patched = True
    return handle


def _idle_until_a_request(initiate):
    """hypercorn's ``H2Protocol.initiate``, starting the keep-alive timeout again: the preface of an HTTP/2 connection
    is read as an HTTP/1.1 request, which stops it, and it would only start once a request is answered."""

    async def start(self, *args, **kwargs):
        await initiate(self, *args, **kwargs)
        await self.send(Updated(idle=self.idle))

    start.patched = True
    return start


def _ending_refused_websockets(send_error_response):
    """hypercorn's ``WSStream._send_error_response``, ending the stream then: when the server itself refuses a WebSocket
    (an invalid handshake, or data sent before it is accepted), hypercorn forgets that the stream is over."""
    from hypercorn.protocol.events import StreamClosed

    async def refuse(self, status_code):
        await send_error_response(self, status_code)
        await self.send(StreamClosed(stream_id=self.stream_id))

    refuse.patched = True
    return refuse


def _releasing_blocked_responses(send_task):
    """hypercorn's ``H2Protocol.send_task``, releasing the responses that wait for it when it ends: nothing else empties
    their buffers. A cancelled request still answers ``500``, and would wait forever for a task cancelled with it."""

    async def send(self):
        try:
            await send_task(self)
        finally:
            for buffer in list(self.stream_buffers.values()):
                await buffer.close()

    send.patched = True
    return send


def _resetting_failed_connections(read_data):
    """hypercorn's ``TCPServer._read_data``, resetting the connection when it is cancelled or fails while its client does
    not take what is held for it: hypercorn then waits for the requests of the connection, whose last writes would wait
    for the client."""

    async def read(self):
        try:
            await read_data(self)
        except BaseException:
            if self.writer.transport.get_write_buffer_size():
                _reset(self.writer)
            raise

    read.patched = True
    return read


def _refusing_malformed_http1_requests(create_stream):
    """hypercorn's ``H11Protocol._create_stream``, answering ``400`` to a request with a header it cannot decode (those of
    a WebSocket handshake), as :func:`_refuse_stream` does over HTTP/2, then closing the connection."""

    async def create(self, request):
        try:
            await create_stream(self, request)
        except UnicodeDecodeError as exc:
            # Not the message of the exception: it holds the header.
            logger.warning("HTTP/1.1 request refused, it cannot be handled.", error=type(exc).__name__)
            await self._send_error_response(400)
            await self.send(Closed())

    create.patched = True
    return create


def _origins(failure: BaseException) -> list[str]:
    """The type of each exception of a failure, those it groups and those it was raised after included, and the file and
    line that raised it. Not their messages: they can hold a path, a query or a header."""
    origins, seen, pending = {}, set(), deque([failure])
    while pending:
        exc = pending.popleft()
        if exc is None or id(exc) in seen:
            continue
        seen.add(id(exc))
        if isinstance(exc, BaseExceptionGroup):
            pending.extend(exc.exceptions)
        elif isinstance(exc, Exception):  # not the cancellations that come with it
            frames = [f"{frame.f_code.co_filename}:{line}" for frame, line in traceback.walk_tb(exc.__traceback__)]
            origins[" at ".join([type(exc).__name__, *frames[-1:]])] = None
        pending.append(exc.__context__)
    return list(origins)


def _failing_alone(run):
    """hypercorn's ``TCPServer.run``, where whatever the server fails on ends that connection only: an exception leaving
    it would end the stop of the server for every connection, their requests cut, with exit code 1. The last resort: it
    costs the connection all its requests, where the patches above keep them.

    A cancelled connection is left to hypercorn, which cancels those still open once the graceful time is over."""

    async def contained(self):
        try:
            await run(self)
        except Exception as exc:
            _reset(self.writer)  # unless closed already
            if (timer := getattr(self, DRAIN_TIMER, None)) is not None:
                timer.cancel()
            logger.error("Connection ended, the server failed to handle it.", errors=_origins(exc))

    contained.patched = True
    return contained


def bound_http2_response_buffers():
    """An HTTP/2 response waits for its client like an HTTP/1.1 one, instead of piling up in memory, so that the send
    timeout cuts a client that does not read, and a response cut short resets its stream. Written for hypercorn 0.17,
    the version pinned."""
    from hypercorn.protocol.h2 import H2Protocol, StreamBuffer

    if StreamBuffer.pop is not _pop_resuming_once_drained:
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
        TCPServer.protocol_send = _ending_as_asked(TCPServer.protocol_send)
        TCPServer._close = _resetting_once_drain_times_out(TCPServer._close)
        TCPServer._initiate_server_close = _resetting_once_drain_times_out(TCPServer._initiate_server_close)
    if not getattr(H11Protocol.stream_send, "patched", False):
        H11Protocol.stream_send = _resetting_cut_http1_responses(H11Protocol.stream_send)


def discard_unread_bodies():
    """A request body the application does not read never blocks its connection, nor keeps it once the client left, and
    the client gets the whole answer even while it still sends. Written for hypercorn 0.17, the version pinned."""
    from hypercorn.asyncio.task_group import TaskGroup
    from hypercorn.protocol.h11 import H11Protocol

    if not getattr(TaskGroup.spawn_app, "patched", False):
        TaskGroup.spawn_app = _never_waiting_for_unread_bodies(TaskGroup.spawn_app)
    if not getattr(H11Protocol.handle, "patched", False):
        H11Protocol.stream_send = _lingering_after_early_answers(H11Protocol.stream_send)
        H11Protocol.handle = _discarding_after_early_answers(
            _reading_no_further_request_once_closed(H11Protocol.handle)
        )


def contain_http2_failures():
    """A request the server cannot handle never costs its HTTP/2 connection more than itself, and a connection whose
    tasks are cancelled, whatever the reason, is released. Written for hypercorn 0.17, the version pinned."""
    from hypercorn.asyncio.tcp_server import TCPServer
    from hypercorn.protocol.h2 import H2Protocol

    if not getattr(H2Protocol._handle_events, "patched", False):
        H2Protocol._handle_events = _failing_one_stream_at_a_time(H2Protocol._handle_events)
        H2Protocol.send_task = _releasing_blocked_responses(H2Protocol.send_task)
    if not getattr(TCPServer._read_data, "patched", False):
        TCPServer._read_data = _resetting_failed_connections(TCPServer._read_data)


def close_idle_connections():
    """A connection without a request left is always closed by its keep-alive timeout, see also
    :func:`_failing_one_stream_at_a_time`. Written for hypercorn 0.17, the version pinned."""
    from hypercorn.protocol.h2 import H2Protocol
    from hypercorn.protocol.ws_stream import WSStream

    if not getattr(H2Protocol.initiate, "patched", False):
        H2Protocol.initiate = _idle_until_a_request(H2Protocol.initiate)
        WSStream._send_error_response = _ending_refused_websockets(WSStream._send_error_response)


def _ignoring_h2c_upgrade(check_protocol):
    """hypercorn's ``H11Protocol._check_protocol``, ignoring ``Upgrade: h2c`` so requests are served over HTTP/1.1:
    RFC 9113 (section 3.1) dropped the upgrade (RFC 9110 section 7.8 lets a server ignore it), and hypercorn 0.17
    crashes on it with h2 4.4+. Prior knowledge (``PRI * HTTP/2.0``) is left to hypercorn."""
    from hypercorn.protocol.h11 import H2ProtocolAssumedError

    async def check(self, event):
        if event.method == b"PRI" and event.target == b"*" and event.http_version == b"2.0":
            raise H2ProtocolAssumedError(b"PRI * HTTP/2.0\r\n\r\n" + self.connection.trailing_data[0])

    check.patched = True
    return check


def contain_connection_failures():
    """Whatever the server fails on costs one connection, never the others nor the stop of the server. Written for
    hypercorn 0.17, the version pinned."""
    from hypercorn.asyncio.tcp_server import TCPServer
    from hypercorn.protocol.h11 import H11Protocol

    if not getattr(TCPServer.run, "patched", False):
        TCPServer.run = _failing_alone(TCPServer.run)
        H11Protocol._create_stream = _refusing_malformed_http1_requests(H11Protocol._create_stream)


def ignore_h2c_upgrade():
    """A client asking for the removed ``Upgrade: h2c`` is answered over HTTP/1.1 instead of receiving ``101`` and
    losing its connection. Written for hypercorn 0.17, the version pinned."""
    from hypercorn.protocol.h11 import H11Protocol

    if not getattr(H11Protocol._check_protocol, "patched", False):
        H11Protocol._check_protocol = _ignoring_h2c_upgrade(H11Protocol._check_protocol)


def patch_hypercorn():
    """Applies every patch above, once per process. Raises ``AttributeError`` when hypercorn lacks what one replaces."""
    bound_http2_response_buffers()
    release_stalled_connections()
    discard_unread_bodies()
    contain_http2_failures()
    close_idle_connections()
    contain_connection_failures()
    ignore_h2c_upgrade()


class HypercornAdapter:
    def __init__(self, system: System):
        self.system = system

    def _create_hypercorn_config(self, binds):
        """
        Creates a hypercorn config object.

        :return: hypercorn config object
        """
        config = Config()
        config.bind = [*map(str, binds)]
        config.logger_class = AccessLogger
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

        patch_hypercorn()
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
