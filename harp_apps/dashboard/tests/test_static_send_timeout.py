"""The dashboard's static files are written straight to the server, bypassing the response bridge: they are held to
the same send timeout. A client that reads gets the whole file over HTTP/1.1 and HTTP/2, one that opens no HTTP/2 flow
control window is cut and its stream reset."""

import asyncio
import io
import logging
import os
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

import h2.events
import pytest
from httpx import AsyncClient

from harp.asgi.kernel import ASGIKernel
from harp.asgi.tests.test_kernel_send_timeout import _get, _h2_client
from harp.asgi.tests.test_kernel_slow_readers import _read_http1, _read_http2
from harp.config.adapters.hypercorn import HypercornAdapter
from harp.controllers import DefaultControllerResolver
from harp.utils.network import Bind, get_available_network_port, wait_for_port
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.dashboard.controllers import DashboardController, static
from harp_apps.dashboard.controllers.static import StaticFiles
from harp_apps.dashboard.settings import DashboardSettings
from harp_apps.storage.types import IStorage

from ._mixins import no_sub_controllers

SEND_TIMEOUT = 0.5
ASSET_SIZE = 1024 * 1024


@pytest.fixture
async def dashboard(tmp_path):
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>HARP</title>")
    (tmp_path / "app.js").write_bytes(b"x" * ASSET_SIZE)
    controller = DashboardController(
        storage=cast(IStorage, Mock(spec=IStorage)),
        settings=DashboardSettings(auth={"type": "none"}, devserver={"enabled": True, "port": 5173}),
        http_client=Mock(spec=AsyncClient),
        **no_sub_controllers(),
    )
    controller._ui_devserver_proxy_controller = None
    controller._ui_static_files = StaticFiles({"/": tmp_path})

    kernel = ASGIKernel(
        resolver=DefaultControllerResolver(default_controller=controller),
        send_timeout=SEND_TIMEOUT,
        min_send_rate=1024 * 1024,
    )
    await ASGICommunicator(kernel).asgi_lifespan_startup()
    shutdown = asyncio.Event()
    port = get_available_network_port()
    limits = SimpleNamespace(client_write_timeout=SEND_TIMEOUT, min_response_body_rate=1024 * 1024)
    system = SimpleNamespace(binds=[Bind("127.0.0.1", port)], asgi_app=kernel, config={"proxy": limits})
    running = asyncio.ensure_future(HypercornAdapter(system).serve(shutdown_trigger=shutdown.wait))
    await asyncio.to_thread(wait_for_port, port, "127.0.0.1")
    try:
        yield port
    finally:
        shutdown.set()
        await asyncio.wait_for(running, 10)


@pytest.mark.parametrize("read", [_read_http1, _read_http2], ids=["http1", "h2c"])
async def test_a_reading_client_gets_the_whole_static_file(dashboard, read):
    assert await read(dashboard, b"/app.js", float("inf")) == ASSET_SIZE


async def test_an_http2_client_that_opens_no_window_on_a_static_file_is_cut(dashboard, caplog):
    caplog.set_level(logging.WARNING)
    reader, writer, connection = await _h2_client(dashboard, window=0)
    _get(connection, b"/app.js")
    writer.write(connection.data_to_send())
    loop = asyncio.get_running_loop()
    start = loop.time()

    async def reset():  # settings and pings answered, the stream never gets a window
        while data := await reader.read(65535):
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.StreamReset) and event.stream_id == 1:
                    return
            writer.write(connection.data_to_send())

    try:
        await asyncio.wait_for(reset(), 5)
    finally:
        writer.close()

    assert loop.time() - start >= SEND_TIMEOUT
    assert [record.levelname for record in caplog.records if record.name == "harp.asgi.kernel"] == ["WARNING"]


@pytest.fixture
def shortened(monkeypatch):
    """Truncates a static file once it is hashed, as its transfer starts."""

    def spy(path, mode, opener=None):
        file = io.BufferedReader(io.FileIO(path, opener=opener))
        read = file.read

        def truncated(size):
            os.truncate(path, 0)
            return read(size)

        file.read = truncated
        return file

    monkeypatch.setattr(static, "open", spy, raising=False)


async def test_a_file_shortened_during_its_transfer_closes_the_http1_connection(dashboard, shortened):
    reader, writer = await asyncio.open_connection("127.0.0.1", dashboard)
    writer.write(b"GET /app.js HTTP/1.1\r\nHost: localhost\r\n\r\n")
    received = b""

    async def until_closed():  # a whole response would leave the connection open
        nonlocal received
        try:
            while data := await reader.read(65536):
                received += data
        except ConnectionResetError:
            pass

    try:
        await asyncio.wait_for(until_closed(), 5)
    finally:
        writer.close()

    assert len(received.partition(b"\r\n\r\n")[2]) < ASSET_SIZE


async def test_a_file_shortened_during_its_transfer_never_ends_the_http2_stream(dashboard, shortened):
    reader, writer, connection = await _h2_client(dashboard, window=ASSET_SIZE)
    _get(connection, b"/app.js")
    writer.write(connection.data_to_send())

    async def outcome():
        while data := await reader.read(65535):
            for event in connection.receive_data(data):
                if isinstance(event, (h2.events.StreamReset, h2.events.StreamEnded)):
                    return type(event)
            writer.write(connection.data_to_send())

    try:
        ended_as = await asyncio.wait_for(outcome(), 5)
    finally:
        writer.close()

    assert ended_as is not h2.events.StreamEnded


@pytest.fixture
def open_files(monkeypatch):
    """How many static files are open, recorded at each opening."""
    files, counts = [], []

    def spy(path, mode, opener=None):
        files.append(io.BufferedReader(io.FileIO(path, opener=opener)))
        counts.append(sum(not file.closed for file in files))
        return files[-1]

    monkeypatch.setattr(static, "open", spy, raising=False)
    return counts


async def test_http2_requests_reset_at_once_do_not_pile_up_open_files(dashboard, open_files):
    reader, writer, connection = await _h2_client(dashboard, window=65535)
    for stream_id in range(1, 601, 2):
        _get(connection, b"/app.js", stream_id=stream_id)
        connection.reset_stream(stream_id)
    _get(connection, b"/", stream_id=601)
    writer.write(connection.data_to_send())

    async def answered():
        while data := await reader.read(65535):
            for event in connection.receive_data(data):
                if isinstance(event, h2.events.StreamEnded) and event.stream_id == 601:
                    return
            writer.write(connection.data_to_send())

    try:
        await asyncio.wait_for(answered(), 10)
    finally:
        writer.close()

    assert max(open_files) == 1
