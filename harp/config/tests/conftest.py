import asyncio
import sys

import pytest
from hypercorn.config import Config

from .hypercorn_server import GRACEFUL_TIMEOUT, SOON, Server


@pytest.fixture
async def server(monkeypatch):
    monkeypatch.setattr(Config, "keep_alive_timeout", 0.2)
    server = Server()
    await server.start()
    try:
        yield server
    finally:
        server.answer.set()
        if not await server.stop():
            # cancelled again, whatever is still blocked lets go
            for task in asyncio.all_tasks() - {asyncio.current_task()}:
                if "hypercorn" in task.get_coro().cr_code.co_filename:
                    task.cancel()
            await asyncio.wait({server.running}, timeout=SOON)


@pytest.fixture(
    params=[
        "asyncio",
        pytest.param("uvloop", marks=pytest.mark.skipif(sys.platform == "win32", reason="no uvloop on this platform")),
    ]
)
def run(request, monkeypatch):
    """Runs a scenario given a started server on each loop, and fails on any exception that only the loop saw.

    The servers of the asyncio loop wait for their connections without a limit once closed, so hypercorn only gets to
    its graceful timeout when the clients leave: that wait is skipped, to cancel connections on this loop too."""

    async def closed_at_once(self):
        pass

    monkeypatch.setattr(asyncio.Server, "wait_closed", closed_at_once)
    monkeypatch.setattr(Config, "graceful_timeout", GRACEFUL_TIMEOUT)
    monkeypatch.setattr(Config, "keep_alive_timeout", 60)

    def run(scenario, app=None):
        unhandled = []

        async def main():
            asyncio.get_running_loop().set_exception_handler(lambda _, context: unhandled.append(context))
            server = Server(app)
            await server.start()
            return await scenario(server)

        loop_factory = pytest.importorskip("uvloop").new_event_loop if request.param == "uvloop" else None
        result = asyncio.run(main(), loop_factory=loop_factory)
        assert not unhandled
        return result

    return run
