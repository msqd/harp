"""A server run by the hypercorn adapter in the test's own loop, and a client that sends it what it is told to."""

import asyncio
import socket
from types import SimpleNamespace

import h2.config
import h2.connection
import h2.events
import h2.settings

from harp.asgi.kernel import ASGIKernel
from harp.config.adapters.hypercorn import HypercornAdapter
from harp.controllers import DefaultControllerResolver
from harp.http import ClientDisconnected, HttpRequest, HttpResponse
from harp.utils.network import Bind, get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator

#: Far below the time a client is given to take what the server holds for it (a minute), which would release it too.
SOON = 3
#: The seconds the servers of the ``run`` fixture give the pending requests once stopped.
GRACEFUL_TIMEOUT = 0.5
LARGE = 8 * 1024 * 1024


def connection_tasks() -> set[asyncio.Task]:
    """The live connections of the server: hypercorn runs each in a task, done once its socket is closed."""
    return {task for task in asyncio.all_tasks() if task.get_coro().__qualname__.endswith("_server_callback")}


class Server:
    """Serves ``app``, by default the kernel with :meth:`controller`."""

    def __init__(self, app=None):
        self.app = app
        self.port = get_available_network_port()
        self.shutdown = asyncio.Event()
        self.reached = asyncio.Event()
        self.answer = asyncio.Event()
        #: What a request to ``/read`` made of its body: the whole of it, or that its client left before its end.
        self.bodies: asyncio.Queue[bytes | ClientDisconnected] = asyncio.Queue()

    async def controller(self, request: HttpRequest):
        if request.method == "POST" and request.path in ("/refused", "/refused-for-good", "/large"):
            await asyncio.sleep(0.1)  # as checking a password would: time for the body to pile up
        if request.path == "/pending":
            self.reached.set()
            await self.answer.wait()
        if request.path == "/large":
            return HttpResponse(b"x" * LARGE, headers={"content-length": str(LARGE)})
        if request.path == "/read":
            self.reached.set()
            await self.answer.wait()
            try:
                await self.bodies.put(await request.aread())
            except ClientDisconnected as exc:
                await self.bodies.put(exc)
        if request.path == "/refused":
            return HttpResponse(b"refused", status=401, headers={"content-length": "7"})
        if request.path == "/refused-for-good":
            return HttpResponse(b"refused", status=413, headers={"content-length": "7", "connection": "close"})
        return HttpResponse(request.path.encode())

    async def start(self):
        if self.app is None:
            self.app = ASGIKernel(resolver=DefaultControllerResolver(default_controller=self.controller))
            await ASGICommunicator(self.app).asgi_lifespan_startup()
        system = SimpleNamespace(binds=[Bind("127.0.0.1", self.port)], asgi_app=self.app, config={})
        self.running = asyncio.ensure_future(HypercornAdapter(system).serve(shutdown_trigger=self.shutdown.wait))
        await asyncio.to_thread(wait_for_port, self.port, "127.0.0.1")

    async def stop(self, *, within: float = SOON) -> bool:
        """Whether the server ends in time; raises what it ended on."""
        self.shutdown.set()
        done, _ = await asyncio.wait({self.running}, timeout=within)
        for running in done:
            running.result()
        return bool(done)

    async def released(self, *, within: float = SOON) -> bool:
        """Whether every connection ends in time."""
        tasks = connection_tasks()
        return not tasks or not (await asyncio.wait(tasks, timeout=within))[1]


def headers(path: bytes = b"/", method: bytes = b"GET"):
    return [(b":method", method), (b":path", path), (b":scheme", b"http"), (b":authority", b"localhost")]


class Client:
    """An HTTP/2 client that sends what it is told to, valid or not."""

    @classmethod
    async def connect(cls, port: int, *, window: int = 65535, receive_buffer: int | None = None):
        self = cls()
        sock = socket.socket()
        if receive_buffer:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, receive_buffer)
        sock.connect(("127.0.0.1", port))
        sock.setblocking(False)
        self.reader, self.writer = await asyncio.open_connection(sock=sock)
        self.connection = h2.connection.H2Connection(
            h2.config.H2Configuration(
                client_side=True,
                header_encoding=None,
                validate_outbound_headers=False,
                normalize_outbound_headers=False,
            )
        )
        self.connection.local_settings = h2.settings.Settings(
            client=True, initial_values={h2.settings.SettingCodes.INITIAL_WINDOW_SIZE: window}
        )
        self.connection.initiate_connection()
        if window > 65535:
            self.connection.increment_flow_control_window(window - 65535)
        self.events = []
        return self

    async def request(self, stream_id: int, request_headers, *, end_stream=True):
        self.connection.send_headers(stream_id, request_headers, end_stream=end_stream)
        await self.flush()

    async def flush(self):
        self.writer.write(self.connection.data_to_send())
        await self.writer.drain()

    async def until(self, found, *, within: float = SOON):
        """Reads until an event satisfies ``found``, and returns it: none if the server hangs up or stays silent."""
        try:
            async with asyncio.timeout(within):
                while (event := next(filter(found, self.events), None)) is None:
                    if not (data := await self.reader.read(65536)):
                        return None
                    self.events += self.connection.receive_data(data)
                    await self.flush()
                return event
        except (TimeoutError, ConnectionError):
            return None

    async def status(self, stream_id: int, *, within: float = SOON) -> int | None:
        """The status of the response, once it is complete."""

        def ended(event):
            return isinstance(event, h2.events.StreamEnded) and event.stream_id == stream_id

        if await self.until(ended, within=within) is None:
            return None
        (response,) = (
            event
            for event in self.events
            if isinstance(event, h2.events.ResponseReceived) and event.stream_id == stream_id
        )
        return int(dict(response.headers)[b":status"])

    def leave(self):
        self.writer.close()
