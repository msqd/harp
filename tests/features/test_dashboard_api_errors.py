"""
Every error of the dashboard API answers one JSON envelope, ``{"status", "code", "message"}``, through the full stack.
"""

import asyncio
import json
import logging
from unittest.mock import AsyncMock

import pytest

import harp
from harp.http import HttpResponse
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.views.json import json as json_view
from harp_apps.dashboard.controllers import DashboardController

from tests.features.test_dashboard_default_auth import (
    DASHBOARD_PORT,
    basic,
    boot,  # noqa: F401 (fixture)
    header,
    logged_credentials,
    static_assets,  # noqa: F401 (fixture)
)

OPEN = {"auth": {"type": "none"}}
JSON = [(b"content-type", b"application/json")]


async def request(client, method, path, *, headers=None, body=b""):
    return await client.http_request(method, path, headers=headers, body=body, port=DASHBOARD_PORT)


def assert_envelope(response, status, code):
    assert response["status"] == status, response["body"]
    assert header(response, b"content-type") == b"application/json"
    body = json.loads(response["body"])
    assert set(body) == {"status", "code", "message"}
    assert (body["status"], body["code"]) == (status, code)
    assert body["message"]
    assert "Traceback" not in body["message"]
    return body


async def test_unauthenticated_requests_all_get_the_same_answer(boot, caplog):  # noqa: F811
    _, client = await boot()
    (credentials,) = logged_credentials(caplog)
    wrong = basic(credentials["username"], "wrong")
    targets = [
        ("GET", "/"),
        ("GET", "/api/system"),
        ("GET", "/api/unknown"),
        ("GET", "/api/overview?timeRange=nope"),
        ("GET", "/api/transactions/?page=abc"),
        ("POST", "/api/system"),
        ("OPTIONS", "/api/system"),
        ("HEAD", "/api/system"),
        ("PUT", "/api/system/proxy"),
        ("GET", "/metrics"),
    ]

    answers = set()
    for method, path in targets:
        for headers in (None, wrong):
            response = await request(client, method, path, headers=headers)
            assert_envelope(response, 401, "unauthorized")
            assert header(response, b"www-authenticate") == b'Basic realm="Harp Dashboard"'
            assert header(response, b"allow") is None
            answers.add(response["body"])

    assert len(answers) == 1


@pytest.mark.parametrize(
    "method, path, headers, status, code",
    [
        ("PUT", "/api/system/proxy", [(b"content-type", b"text/plain")], 415, "unsupported_media_type"),
        ("POST", "/api/system", [], 415, "unsupported_media_type"),
        ("PUT", "/api/system/proxy", [*JSON, (b"sec-fetch-site", b"cross-site")], 403, "forbidden"),
        ("POST", "/api/system", [*JSON, (b"origin", b"http://evil.test")], 403, "forbidden"),
    ],
)
async def test_refused_requests(boot, method, path, headers, status, code):  # noqa: F811
    _, client = await boot(OPEN)

    assert_envelope(await request(client, method, path, headers=headers), status, code)


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("GET", "/api/unknown", b""),
        ("GET", "/api/blobs/unknown", b""),
        ("GET", "/api/transactions/unknown", b""),
        ("PUT", "/api/transactions/unknown/flags/favorite", b""),
        ("DELETE", "/api/transactions/unknown/flags/favorite", b""),
        ("PUT", "/api/system/proxy", b'{"endpoint": "nope", "action": "up", "index": 0}'),
        ("PUT", "/api/system/proxy", b'{"endpoint": "test", "action": "up", "index": 7}'),
    ],
)
async def test_unknown_resources(boot, method, path, body):  # noqa: F811
    _, client = await boot(OPEN)

    assert_envelope(await request(client, method, path, headers=JSON, body=body), 404, "not_found")


async def test_unknown_api_paths_are_not_forwarded_to_the_devserver(boot):  # noqa: F811
    system, client = await boot(OPEN)
    devserver = AsyncMock(return_value=HttpResponse(b"<html></html>"))
    system.provider.get("dashboard.controller")._ui_devserver_proxy_controller = devserver

    assert_envelope(await request(client, "GET", "/api/unknown"), 404, "not_found")
    devserver.assert_not_awaited()


@pytest.mark.parametrize(
    "method, path, allow",
    [
        ("POST", "/api/blobs/x", "GET"),
        ("DELETE", "/api/overview", "GET"),
        ("PUT", "/api/overview/summary", "GET"),
        ("POST", "/api/system", "GET"),
        ("POST", "/api/system/proxy", "GET, PUT"),
        ("DELETE", "/api/system/settings", "GET"),
        ("PUT", "/api/system/dependencies", "GET"),
        ("PUT", "/api/system/storage", "GET"),
        ("POST", "/api/transactions/", "GET"),
        ("PUT", "/api/transactions/filters", "GET"),
        ("DELETE", "/api/transactions/x", "GET"),
        ("GET", "/api/transactions/x/flags/favorite", "DELETE, PUT"),
        ("POST", "/api/transactions/x/flags/favorite", "DELETE, PUT"),
        ("OPTIONS", "/api/system", "GET"),
        ("OPTIONS", "/api/system/proxy", "GET, PUT"),
        ("HEAD", "/api/system", "GET"),
        ("HEAD", "/api/transactions/x/flags/favorite", "DELETE, PUT"),
    ],
)
async def test_wrong_method(boot, method, path, allow):  # noqa: F811
    _, client = await boot(OPEN)

    response = await request(client, method, path, headers=JSON)

    assert_envelope(response, 405, "method_not_allowed")
    assert header(response, b"allow") == allow.encode()


def proxy_input(**overrides):
    return json.dumps({"endpoint": "test", "action": "down", "index": 0} | overrides).encode()


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("GET", "/api/overview?timeRange=nope", b""),
        ("GET", "/api/overview?timeRange=", b""),
        ("GET", "/api/transactions/?page=abc", b""),
        ("GET", f"/api/transactions/?page={10**30}", b""),
        ("GET", "/api/transactions/?cursor=a%00b", b""),
        ("GET", "/api/transactions/?from=nope", b""),
        ("GET", "/api/transactions/filters?to=nope", b""),
        ("GET", "/api/transactions/?tag=nope", b""),
        ("PUT", "/api/transactions/x/flags/nope", b""),
        ("PUT", "/api/system/proxy", b""),
        ("PUT", "/api/system/proxy", b"{"),
        ("PUT", "/api/system/proxy", proxy_input(action="explode")),
        ("PUT", "/api/system/proxy", proxy_input(index=-1)),
        ("PUT", "/api/system/proxy", proxy_input(index="first")),
    ],
)
async def test_bad_input(boot, method, path, body):  # noqa: F811
    _, client = await boot(OPEN)

    assert_envelope(await request(client, method, path, headers=JSON, body=body), 400, "invalid_parameter")


async def test_empty_time_range_is_refused_with_transactions_recorded(boot):  # noqa: F811
    _, client = await boot(OPEN)
    assert (await client.http_get("/echo", port=80))["status"] == 200
    for _attempt in range(100):  # recorded by the storage worker
        if json.loads((await request(client, "GET", "/api/transactions/"))["body"])["total"]:
            break
        await asyncio.sleep(0.05)

    assert_envelope(await request(client, "GET", "/api/overview?timeRange="), 400, "invalid_parameter")


async def test_negative_remote_index_changes_nothing(boot):  # noqa: F811
    _, client = await boot(OPEN)
    before = (await request(client, "GET", "/api/system/proxy"))["body"]

    await request(client, "PUT", "/api/system/proxy", headers=JSON, body=proxy_input(index=-1))

    assert (await request(client, "GET", "/api/system/proxy"))["body"] == before


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_nul_byte_in_a_request_is_never_a_server_error(sql_engine, boot):  # noqa: F811
    """PostgreSQL refuses NUL bytes in text: such an identifier matches nothing."""
    _, client = await boot(OPEN, storage_url=sql_engine.url.render_as_string(hide_password=False))

    for method, path, body in [
        ("GET", "/api/blobs/a%00b", b""),
        ("GET", "/api/transactions/a%00b", b""),
        ("PUT", "/api/transactions/a%00b/flags/favorite", b""),
    ]:
        assert_envelope(await request(client, method, path, headers=JSON, body=body), 404, "not_found")

    for path in ("/api/overview?endpoint=a%00b", "/api/transactions/?search=a%00b&endpoint=a%00b"):
        response = await request(client, "GET", path)
        assert response["status"] == 200, (path, response["body"])


class Unserializable:
    pass


@pytest.mark.parametrize("debug", [False, True])
@pytest.mark.parametrize(
    "failure",
    [
        AsyncMock(side_effect=RuntimeError("secret detail")),
        AsyncMock(return_value=json_view({"secret detail": Unserializable()})),
    ],
    ids=["handler raises", "view value cannot be serialised"],
)
async def test_internal_errors(boot, monkeypatch, caplog, debug, failure):  # noqa: F811
    monkeypatch.setattr(harp, "DEBUG", debug)
    _, client = await boot(OPEN)
    monkeypatch.setattr(DashboardController, "_handle", failure)

    response = await request(client, "GET", "/api/system")

    body = assert_envelope(response, 500, "internal_error")
    assert "secret detail" not in body["message"]
    assert [record for record in caplog.records if record.levelno == logging.ERROR]


async def recorded_transaction(client):
    """Sends one request through the proxy, and returns its transaction once the storage worker recorded it."""
    assert (await client.http_request("POST", "/echo", body=b"hello", port=80))["status"] == 200
    for _attempt in range(100):
        items = json.loads((await request(client, "GET", "/api/transactions/"))["body"])["items"]
        if items:
            return items[0]
        await asyncio.sleep(0.05)
    raise AssertionError("The transaction was never recorded.")


async def test_valid_requests_answer_on_every_route(boot):  # noqa: F811
    system, client = await boot(OPEN)
    transaction = await recorded_transaction(client)
    routes = {
        ("GET", "/api/blobs/{id}"): transaction["messages"][0]["body"],
        ("GET", "/api/overview"): None,
        ("GET", "/api/overview/summary"): None,
        ("GET", "/api/system"): None,
        ("GET", "/api/system/dependencies"): None,
        ("GET", "/api/system/proxy"): None,
        ("PUT", "/api/system/proxy"): None,
        ("GET", "/api/system/settings"): None,
        ("GET", "/api/system/storage"): None,
        ("GET", "/api/transactions"): None,
        ("GET", "/api/transactions/filters"): None,
        ("GET", "/api/transactions/{id}"): transaction["id"],
        ("PUT", "/api/transactions/{id}/flags/{flag}"): transaction["id"],
        ("DELETE", "/api/transactions/{id}/flags/{flag}"): transaction["id"],
    }
    registered = system.provider.get("dashboard.router").routes()
    assert set(routes) == {(method, route.path) for route in registered for method in route.methods}

    for (method, path), identifier in routes.items():
        url = path.replace("{id}", identifier or "").replace("{flag}", "favorite")
        body = proxy_input(action="up") if (method, path) == ("PUT", "/api/system/proxy") else b""
        response = await request(client, method, url, headers=JSON, body=body)

        assert response["status"] == 200, (method, url, response["body"])
        expected = b"application/octet-stream" if path == "/api/blobs/{id}" else b"application/json"
        assert header(response, b"content-type") == expected, (method, url)
