import asyncio

import pytest
from hypercorn.config import Config

from .hypercorn_server import SOON, Server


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
