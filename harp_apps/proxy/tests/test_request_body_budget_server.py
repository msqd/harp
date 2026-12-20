"""A body crossing the request body budget is answered 503 through a real server, which closes the connection (#2006)."""

import asyncio

import httpx
from hypercorn.asyncio import serve
from hypercorn.config import Config

from harp.asgi import ASGIKernel
from harp.controllers import DefaultControllerResolver
from harp.utils.network import get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.proxy.budget import RequestBodyBudget
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote

BUDGET = 64 * 1024


async def test_a_chunked_body_crossing_the_budget_gets_503_and_the_connection_closed():
    shutdown, port = asyncio.Event(), get_available_network_port()
    budget = RequestBodyBudget(BUDGET)
    assert budget.charge(BUDGET // 2)  # held by another request in flight
    controller = HttpProxyController(
        Remote.from_settings_dict({"endpoints": [{"url": "http://127.0.0.1:9/"}]}),
        http_client=httpx.AsyncClient(),
        name="api",
        request_body_budget=budget,
    )
    kernel = ASGIKernel(resolver=DefaultControllerResolver(default_controller=controller))
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    config = Config()
    config.bind = [f"127.0.0.1:{port}"]
    server = asyncio.ensure_future(serve(kernel, config=config, shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")

    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        chunk = b"x" * (BUDGET // 2)
        writer.write(
            b"POST / HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n"
            + f"{len(chunk):x}\r\n".encode()
            + chunk
            + b"\r\n"
        )
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), timeout=10)  # until the server closes the connection
        writer.close()
    finally:
        shutdown.set()
        await server

    head = answer.split(b"\r\n\r\n", 1)[0].lower()
    assert head.startswith(b"http/1.1 503")
    assert b"\r\nretry-after: 1" in head
    assert b"\r\nconnection: close" in head
    assert budget.used == BUDGET // 2
