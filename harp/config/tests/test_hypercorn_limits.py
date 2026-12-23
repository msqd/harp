"""The server's limits come from the http_server settings and reach Hypercorn: HTTP/2 streams per connection, and the
listen backlog, the only connection bound Hypercorn offers (#2008)."""

import select
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import h2.config
import h2.connection
import h2.errors
import h2.events
import h2.exceptions
import pytest
from pydantic import ValidationError

from harp.config.adapters.hypercorn import HypercornAdapter
from harp_apps.http_server.settings import HttpServerSettings
from harp_apps.proxy.settings import ProxySettings


def hypercorn_config(binds=(), **settings):
    system = SimpleNamespace(config={"http_server": HttpServerSettings(**settings)})
    return HypercornAdapter(system=system)._create_hypercorn_config(binds)


def test_defaults_cap_http2_streams_at_32_and_keep_the_backlog():
    config = hypercorn_config()

    assert config.h2_max_concurrent_streams == 32
    assert config.backlog == 100


def test_the_settings_reach_hypercorn():
    config = hypercorn_config(http2_max_concurrent_streams=8, backlog=20)

    assert config.h2_max_concurrent_streams == 8
    assert config.backlog == 20


def test_the_limits_apply_to_every_bound_port_the_dashboard_one_included():
    config = hypercorn_config(binds=["0.0.0.0:4000", "0.0.0.0:4080"], backlog=20)

    assert config.bind == ["0.0.0.0:4000", "0.0.0.0:4080"]
    assert config.backlog == 20


def test_without_the_http_server_app_the_defaults_apply():
    config = HypercornAdapter(system=SimpleNamespace(config={}))._create_hypercorn_config([])

    assert config.h2_max_concurrent_streams == 32
    assert config.backlog == 100


def test_the_proxy_settings_no_longer_carry_the_limits():
    # an unknown proxy key is refused like any other: ProxySettings forbids extra fields
    for name in ("http2_max_concurrent_streams", "backlog"):
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            ProxySettings(**{name: 8})


@pytest.mark.parametrize("name", ["http2_max_concurrent_streams", "backlog"])
def test_a_limit_must_be_positive(name):
    with pytest.raises(ValueError):
        HttpServerSettings(**{name: 0})


SERVER = """
import asyncio, sys
from types import SimpleNamespace
from hypercorn.asyncio import serve
from harp.config.adapters.hypercorn import HypercornAdapter
from harp_apps.http_server.settings import HttpServerSettings

async def app(scope, receive, send):
    if scope["type"] != "http":
        return
    await asyncio.sleep(1)
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})

config = HypercornAdapter(
    SimpleNamespace(config={"http_server": HttpServerSettings(http2_max_concurrent_streams=int(sys.argv[2]))})
)._create_hypercorn_config([])
config.bind = ["127.0.0.1:" + sys.argv[1]]
asyncio.run(serve(app, config))
"""


@pytest.fixture
def server_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen([sys.executable, "-c", SERVER, str(port), "2"])
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.1).close()
                break
            except OSError:
                time.sleep(0.1)
        yield port
    finally:
        process.terminate()
        process.wait(timeout=10)


def exchange(conn, sock, until, timeout=5):
    """Feeds the connection with what the server sends, until ``until(events)`` holds."""
    events = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not until(events):
        if select.select([sock], [], [], 0.1)[0]:
            data = sock.recv(65536)
            if not data:
                break
            events += conn.receive_data(data)
            sock.sendall(conn.data_to_send())
    return events


def test_streams_beyond_the_cap_are_not_served_on_one_connection(server_port):
    conn = h2.connection.H2Connection(h2.config.H2Configuration(client_side=True))
    sock = socket.create_connection(("127.0.0.1", server_port))
    conn.initiate_connection()
    sock.sendall(conn.data_to_send())
    exchange(conn, sock, lambda events: any(isinstance(e, h2.events.RemoteSettingsChanged) for e in events))

    assert conn.remote_settings.max_concurrent_streams == 2

    headers = [(":method", "GET"), (":path", "/"), (":scheme", "http"), (":authority", "localhost")]
    for stream_id in (1, 3):
        conn.send_headers(stream_id, headers, end_stream=True)
    # a well-behaved client waits for a free slot: the h2 library refuses a third stream on its own
    with pytest.raises(h2.exceptions.TooManyStreamsError):
        conn.send_headers(5, headers, end_stream=True)

    # a client ignoring the advertised cap is cut: Hypercorn answers GOAWAY (PROTOCOL_ERROR) and never serves stream 5
    conn.remote_settings.max_concurrent_streams = 100
    conn.remote_settings.acknowledge()
    conn.send_headers(5, headers, end_stream=True)
    sock.sendall(conn.data_to_send())
    events = exchange(conn, sock, lambda events: any(isinstance(e, h2.events.ConnectionTerminated) for e in events))
    (goaway,) = [e for e in events if isinstance(e, h2.events.ConnectionTerminated)]
    assert goaway.error_code == h2.errors.ErrorCodes.PROTOCOL_ERROR
    assert goaway.last_stream_id == 3
    sock.close()
