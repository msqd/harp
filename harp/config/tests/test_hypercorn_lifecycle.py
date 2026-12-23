"""``harp_state`` follows the server lifecycle: ``up`` only once the sockets are bound, ``teardown`` as soon as a
shutdown is requested (#1801)."""

import asyncio
from types import SimpleNamespace

import pytest
from hypercorn.config import Config
from prometheus_client import REGISTRY
from prometheus_client.exposition import generate_latest

from harp.asgi import ASGIKernel
from harp.config.adapters.hypercorn import HypercornAdapter
from harp.controllers import DefaultControllerResolver
from harp.lifecycle import STATE
from harp.utils.network import Bind, get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator


def current_state() -> str:
    exposed = generate_latest(REGISTRY).decode()
    active = [
        line.split('harp_state="')[1].split('"')[0]
        for line in exposed.splitlines()
        if line.startswith("harp_state{") and line.endswith(" 1.0")
    ]
    assert len(active) == 1
    return active[0]


@pytest.fixture
async def system():
    kernel = ASGIKernel(resolver=DefaultControllerResolver())
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    return SimpleNamespace(binds=[Bind("127.0.0.1", get_available_network_port())], asgi_app=kernel, config={})


async def test_state_is_up_once_bound_and_teardown_on_shutdown(system):
    STATE.state("setup")
    shutdown = asyncio.Event()
    server = asyncio.ensure_future(HypercornAdapter(system).serve(shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, system.binds[0].port, "127.0.0.1")

    assert current_state() == "up"

    shutdown.set()
    await asyncio.wait_for(server, 10)

    assert current_state() == "teardown"


async def test_state_stays_setup_when_bind_fails(system, monkeypatch):
    def refuse(self):
        raise OSError("Address already in use")

    monkeypatch.setattr(Config, "create_sockets", refuse)
    STATE.state("setup")

    with pytest.raises(OSError):
        await HypercornAdapter(system).serve(shutdown_trigger=asyncio.Event().wait)

    assert current_state() == "setup"
