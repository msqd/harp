import asyncio
import json
import re
import shlex
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
import sentry_sdk
from pydantic import ValidationError

from harp.commandline.options.server import CommonServerOptions, server_command
from harp.config import ConfigurationBuilder
from harp.config.builders.system import SystemBuilder
from harp.config.defaults import DEFAULT_APPLICATIONS
from harp.config.examples import get_example_filename
from harp.utils.testing.cli import CliRunner
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.contrib.sentry.settings import SentrySettings

SENTRY_APPLICATION = "harp_apps.contrib.sentry"
DSN = "https://fakekey@sentry.example.com/1"


@pytest.fixture(autouse=True)
def no_update_check(monkeypatch):
    monkeypatch.setenv("HARP_NO_UPDATE_CHECK", "1")


def _documented_options():
    """The command written in the example, parsed as ``harp-proxy server`` parses it."""
    command = re.search(r"^# +harp-proxy server (.+)$", Path(get_example_filename("sentry")).read_text(), re.M)
    assert command, "the example does not say how to run it"
    parsed = {}

    @server_command()
    def server(**kwargs):
        parsed.update(kwargs)

    result = CliRunner().invoke(server, shlex.split(command.group(1)))
    assert result.exit_code == 0, result.output
    return CommonServerOptions(**parsed)


async def _boot(options):
    builder = ConfigurationBuilder.from_commandline_options(options)
    return await SystemBuilder(builder.applications, builder.build).abuild()


async def test_the_example_run_as_documented_starts_sentry_and_the_rest_of_harp(sink):
    system = await _boot(_documented_options())

    try:
        assert [init["dsn"] for init in sink.inits] == ["https://examplePublicKey@o0.ingest.sentry.io/0"]
        assert {f"harp_apps.{name}" for name in DEFAULT_APPLICATIONS} <= set(system.config["applications"])
    finally:
        await system.dispose()


INCOMING_SAMPLED = [(b"sentry-trace", b"0123456789abcdef0123456789abcdef-0123456789abcdef-1")]


def _options(*, settings=None, applications=(), upstream="http://127.0.0.1:1/"):
    return CommonServerOptions(
        options=[("sentry.dsn", DSN), *(settings or {}).items()],
        endpoints=[f"api=4998:{upstream}"],
        applications=("http_client", "proxy", SENTRY_APPLICATION),
        enable=applications,
    )


async def _proxy_one_request(options, *, method="GET", path="/", headers=None, body=b""):
    """Sends one request through the proxy to an upstream that refuses connections."""
    system = await _boot(options)
    try:
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        response = await client.http_request(method, path, port=4998, headers=headers, body=body)
        sentry_sdk.flush()
    finally:
        await system.dispose()
    return response


async def test_tracing_is_off_by_default_even_when_the_caller_sampled_the_request(sink):
    response = await _proxy_one_request(_options(), headers=INCOMING_SAMPLED)

    assert response["status"] == 503
    assert len(sink.events) == 1
    assert sink.transactions == []


@pytest.mark.parametrize(
    "rate, headers, traced",
    [("1", None, 1), ("0", None, 0), ("0", INCOMING_SAMPLED, 1)],
    ids=["all-requests", "none-of-its-own", "zero-still-follows-the-caller"],
)
async def test_the_configured_sample_rate_applies(sink, rate, headers, traced):
    await _proxy_one_request(_options(settings={"sentry.traces_sample_rate": rate}), headers=headers)

    assert len(sink.transactions) == traced


@pytest.mark.parametrize("rate", [-0.1, 1.1, float("nan")])
def test_a_sample_rate_outside_zero_to_one_is_refused(rate):
    with pytest.raises(ValidationError, match="traces_sample_rate"):
        SentrySettings(traces_sample_rate=rate)


@pytest.fixture
async def upstream():
    """A local upstream that records the head of each request it receives."""
    received = []

    async def answer(reader, writer):
        received.append((await reader.readuntil(b"\r\n\r\n")).decode().lower())
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 0\r\nconnection: close\r\n\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/", received
    finally:
        server.close()


async def test_with_tracing_off_nothing_about_sentry_is_sent_upstream(sink, upstream):
    url, received = upstream

    response = await _proxy_one_request(_options(upstream=url))

    assert response["status"] == 200
    assert len(received) == 1
    assert "sentry" not in received[0]
    assert "baggage" not in received[0]
    assert "fakekey" not in received[0]


@pytest.mark.parametrize("rate", ["0", "1"])
async def test_with_a_rate_set_the_upstream_gets_the_trace_headers(sink, upstream, monkeypatch, rate):
    monkeypatch.setenv("SENTRY_RELEASE", "release-1")
    url, received = upstream

    response = await _proxy_one_request(_options(settings={"sentry.traces_sample_rate": rate}, upstream=url))

    assert response["status"] == 200
    assert "\r\nsentry-trace: " in received[0]
    baggage = re.search(r"^baggage: (.*)\r$", received[0], re.M).group(1).split(",")
    assert {"sentry-public_key=fakekey", "sentry-environment=production", "sentry-release=release-1"} <= set(baggage)


# The list in docs/apps/contrib/sentry/index.rst, "What Sentry receives". Change both together.
HEADERS_REMOVED_FROM_EVENTS = set(
    """
    authorization cookie set-cookie x-api-key x-forwarded-for x-real-ip
    set_cookie x_api_key x_forwarded_for x_real_ip
    _csrf _csrf_token _session _xsrf aiohttp_session api_key apikey auth connect.sid credentials csrf csrf_token
    csrftoken ip_address mysql_pwd passwd password phpsessid private_key privatekey remote_addr secret session
    sessionid symfony token user_session x_csrftoken xsrf-token
    """.split()
)


def _header_names_the_sdk_knows():
    """Both spellings of every name the SDK filters on, so that a name it adds is tried."""
    try:
        from sentry_sdk.integrations._wsgi_common import SENSITIVE_HEADERS
        from sentry_sdk.scrubber import DEFAULT_DENYLIST, DEFAULT_PII_DENYLIST
    except ImportError as exc:
        pytest.fail(f"The SDK moved the lists of names it filters on, find them again: {exc}", pytrace=False)

    names = [*SENSITIVE_HEADERS, *DEFAULT_DENYLIST, *DEFAULT_PII_DENYLIST]
    return {spelling for name in names for spelling in (name.lower(), name.lower().replace("_", "-"))}


async def test_what_an_error_event_holds(sink):
    unfiltered = {"proxy-authorization", "x-auth-token", "x-unknown"}
    names = sorted(_header_names_the_sdk_knows() | HEADERS_REMOVED_FROM_EVENTS | unfiltered)

    await _proxy_one_request(
        _options(upstream="http://user:upstream-password@127.0.0.1:1/"),
        method="POST",
        path="/orders?key=query-value",
        headers=[(name.encode(), f"value of {name}".encode()) for name in names],
        body=b"request-body",
    )

    [event] = sink.events
    request = event["request"]
    removed = {name for name, value in request["headers"].items() if value != f"value of {name}"} - {"host"}
    assert removed == HEADERS_REMOVED_FROM_EVENTS
    assert unfiltered <= set(request["headers"]) - removed
    assert request["url"].endswith("/orders")
    assert request["query_string"] == "key=query-value"
    assert "request-body" not in json.dumps(event)
    assert "upstream-password" not in json.dumps(event)


async def test_a_storage_error_is_sent_with_the_request_line_it_failed_to_write(sink, upstream, tmp_path):
    url, _ = upstream
    database = tmp_path / "harp.db"
    options = _options(settings={"storage.url": f"sqlite+aiosqlite:///{database}"}, upstream=url)
    options.applications = (*options.applications, "storage")
    system = await _boot(options)
    try:
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        connection = sqlite3.connect(database)
        connection.execute("DROP TABLE messages")
        connection.close()
        response = await client.http_request("GET", "/orders?key=query-value", port=4998)
    finally:
        await system.dispose()  # waits for the pending writes

    assert response["status"] == 200
    messages = [error["value"] for event in sink.events for error in event["exception"]["values"]]
    assert any("INSERT INTO messages" in message and "/orders?key=query-value" in message for message in messages)
    assert {event["level"] for event in sink.events} == {"error"}


BOOT_WITHOUT_DSN = """
import asyncio, sys

from harp.commandline.options.server import CommonServerOptions
from harp.config import ConfigurationBuilder
from harp.config.builders.system import SystemBuilder
from harp.utils.testing.communicators import ASGICommunicator


async def main(dsn):
    builder = ConfigurationBuilder.from_commandline_options(
        CommonServerOptions(
            options=[("sentry.dsn", dsn)] if dsn is not None else [],
            endpoints=["api=4998:http://127.0.0.1:1/"],
            applications=("http_client", "proxy", "harp_apps.contrib.sentry"),
        )
    )
    system = await SystemBuilder(builder.applications, builder.build).abuild()
    client = ASGICommunicator(system.asgi_app)
    await client.asgi_lifespan_startup()
    response = await client.http_get("/", port=4998)
    await system.dispose()
    imported = sorted(name for name in sys.modules if name.startswith("sentry_sdk"))
    print("RESULT", response["status"], imported[:1])


asyncio.run(main(*sys.argv[1:] or [None]))
"""


@pytest.mark.subprocess
@pytest.mark.parametrize("dsn", [None, ""], ids=["no-dsn", "empty-dsn"])
def test_without_a_dsn_the_sdk_is_never_imported(dsn):
    """A fresh interpreter: this one has imported the SDK already."""
    arguments = [] if dsn is None else [dsn]
    result = subprocess.run(
        [sys.executable, "-c", BOOT_WITHOUT_DSN, *arguments], capture_output=True, text=True, timeout=60
    )

    assert "RESULT 503 []" in result.stdout, result.stdout + result.stderr


@pytest.mark.parametrize("source", ["environment", "file"])
async def test_the_dsn_is_read_from(source, sink, monkeypatch, tmp_path):
    options = CommonServerOptions(applications=("http_client", "proxy", SENTRY_APPLICATION))
    if source == "environment":
        monkeypatch.setenv("HARP_SENTRY__DSN", DSN)
    else:
        (tmp_path / "harp.yml").write_text(f"sentry:\n  dsn: {DSN}\n")
        options.files = (str(tmp_path / "harp.yml"),)

    system = await _boot(options)
    await system.dispose()

    assert [init["dsn"] for init in sink.inits] == [DSN]


async def test_enabled_twice_sentry_starts_once_and_reports_an_error_once(sink, tmp_path):
    (tmp_path / "harp.yml").write_text(f"applications: [http_client, proxy, {SENTRY_APPLICATION}]\n")
    options = _options(applications=[SENTRY_APPLICATION])
    options.applications, options.files = (), (str(tmp_path / "harp.yml"),)

    await _proxy_one_request(options)

    assert len(sink.inits) == 1
    assert len(sink.events) == 1


async def test_a_dsn_without_the_application_initialises_nothing(sink):
    system = await _boot(CommonServerOptions(examples=("sentry",), applications=("http_client", "proxy")))
    await system.dispose()

    assert sink.inits == []
