"""A body crossing the request body budget is answered 503 through a real server, which closes the connection (#2006)."""

import asyncio

import httpx
from h2.config import H2Configuration
from h2.connection import H2Connection
from h2.events import ResponseReceived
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


async def test_the_http2_streams_of_one_connection_draw_on_one_client_share():
    shutdown, port = asyncio.Event(), get_available_network_port()
    budget = RequestBodyBudget(BUDGET, client_share=BUDGET // 8)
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
    request = [(":method", "POST"), (":path", "/"), (":scheme", "http"), (":authority", "x")]
    h2 = H2Connection(H2Configuration(client_side=True))
    h2.initiate_connection()

    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        h2.send_headers(1, request)
        h2.send_data(1, b"x" * (BUDGET // 16))  # the first stream's body is held open
        writer.write(h2.data_to_send())
        await until(lambda: budget.used)
        assert budget.clients == {"127.0.0.1": BUDGET // 8}

        h2.send_headers(3, request)
        h2.send_data(3, b"y" * (BUDGET // 16), end_stream=True)
        writer.write(h2.data_to_send())
        second = None
        while second is None:
            for event in h2.receive_data(await asyncio.wait_for(reader.read(65535), timeout=10)):
                if isinstance(event, ResponseReceived) and event.stream_id == 3:
                    second = dict(event.headers)
            writer.write(h2.data_to_send())

        h2.end_stream(1)
        writer.write(h2.data_to_send())
        await until(lambda: not budget.used)
        writer.close()
    finally:
        shutdown.set()
        await server

    assert second[b":status"] == b"503"
    assert second[b"retry-after"] == b"1"
    assert budget.clients == {}


async def until(condition, timeout=10.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)
