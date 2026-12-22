"""An upstream breaking mid-body, through the ASGI server HARP runs (hypercorn, patched as HARP runs it): one warning,
no traceback (#1225)."""

import asyncio
import logging

import httpx
import pytest
from hypercorn.asyncio import serve
from hypercorn.config import Config

from harp.asgi import ASGIKernel
from harp.config.adapters.hypercorn import release_stalled_connections
from harp.controllers import DefaultControllerResolver
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote

UPSTREAM_URL = "http://upstream.test/"


async def _serve_failing_body(error: Exception, caplog):
    """Serve a proxy through hypercorn whose upstream breaks mid-body with ``error``; return what the client saw."""

    async def upstream_body():
        yield b"partial"
        raise error

    controller = HttpProxyController(
        Remote.from_settings_dict({"endpoints": [{"url": UPSTREAM_URL}]}),
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=upstream_body()))
        ),
        name="api",
    )
    kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    release_stalled_connections()
    port, shutdown = get_available_network_port(), asyncio.Event()
    config = Config()
    config.bind = [f"127.0.0.1:{port}"]
    config.errorlog = logging.getLogger("hypercorn.error")  # as harp.config.adapters.hypercorn does
    server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")

    try:
        with caplog.at_level(logging.DEBUG):
            async with httpx.AsyncClient() as client:
                with pytest.raises(httpx.ReadError):  # the connection is reset: the body is not complete
                    async with client.stream("GET", f"http://127.0.0.1:{port}/") as response:
                        assert response.status_code == 200
                        async for _ in response.aiter_raw():
                            pass
            await asyncio.sleep(0.2)
    finally:
        shutdown.set()
        await server


async def test_upstream_breaking_mid_body_is_one_warning_and_the_client_sees_the_connection_reset(caplog):
    await _serve_failing_body(httpx.ReadError("connection reset"), caplog)

    noisy = [r for r in caplog.records if r.levelno >= logging.WARNING or r.exc_info]
    assert len(noisy) == 1, [(r.name, r.getMessage()) for r in noisy]
    assert noisy[0].levelno == logging.WARNING
    assert noisy[0].exc_info is None


async def test_a_failure_that_is_not_the_upstream_going_away_keeps_its_traceback(caplog):
    await _serve_failing_body(KeyError("bug"), caplog)

    with_traceback = [r for r in caplog.records if r.exc_info]
    assert len(with_traceback) == 1
    assert with_traceback[0].exc_info[0] is KeyError
