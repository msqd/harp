import asyncio
import logging
import signal
import sys
from collections.abc import Awaitable, Callable
from typing import cast

from harp import get_logger
from harp.lifecycle import STATE
from harp.settings import DEFAULT_HTTP2_MAX_CONCURRENT_STREAMS, DEFAULT_SERVER_BACKLOG
from harp.config.builders.system import System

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
        config.h2_max_concurrent_streams = DEFAULT_HTTP2_MAX_CONCURRENT_STREAMS
        config.backlog = DEFAULT_SERVER_BACKLOG
        if proxy := self.system.config.get("proxy"):
            config.h2_max_concurrent_streams = proxy.http2_max_concurrent_streams
            config.backlog = proxy.backlog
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

        hypercorn_config = self._create_hypercorn_config(self.system.binds)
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
