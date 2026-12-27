import asyncio
from typing import cast
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import AsyncClient
from multidict import CIMultiDict

from harp.asgi.bridge.requests import HttpRequestAsgiBridge
from harp.config import ConfigurationBuilder
from harp.http import HttpRequest, HttpResponse
from harp.views.json import json
from harp_apps.dashboard.controllers import DashboardController
from harp_apps.dashboard.controllers.blobs import INERT_BLOB_HEADERS
from harp_apps.dashboard.controllers.static import StaticFiles
from harp_apps.dashboard.settings import BasicAuthSettings, DashboardSettings
from harp_apps.dashboard.settings.auth import User
from harp_apps.storage.types import IStorage

from .._mixins import no_sub_controllers

DASHBOARD_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'"
)


def _create_controller(settings: DashboardSettings = None):
    controller = DashboardController(
        storage=cast(IStorage, Mock(spec=IStorage)),
        settings=settings or DashboardSettings(auth={"type": "none"}, devserver={"enabled": True, "port": 5173}),
        http_client=Mock(spec=AsyncClient),
        **no_sub_controllers(),
    )
    controller._ui_devserver_proxy_controller = None
    return controller


async def _connected():
    """The ASGI receive of a client that stays."""
    await asyncio.Event().wait()


def _assert_security_headers(headers):
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "same-origin"
    assert headers["content-security-policy"] == DASHBOARD_CSP


async def test_api_responses_carry_security_headers():
    response = await _create_controller()(HttpRequest(path="/api/nope"), AsyncMock())

    assert response.status == 404
    _assert_security_headers(response.headers)


async def test_json_views_carry_security_headers():
    controller = _create_controller()
    controller._handle = AsyncMock(return_value=json({"a": 1}))

    response = await controller(HttpRequest(path="/api/system"), AsyncMock())

    assert response.status == 200
    assert response.content_type == "application/json"
    assert response.body == b'{"a":1}'
    _assert_security_headers(response.headers)


async def test_default_login_gate_carries_security_headers():
    controller = _create_controller(DashboardSettings(devserver={"enabled": True, "port": 5173}))

    response = await controller(HttpRequest(path="/api/system"), AsyncMock())

    assert response.status == 401
    assert response.headers["www-authenticate"].startswith("Basic")
    _assert_security_headers(response.headers)


async def test_unauthorized_responses_carry_security_headers():
    controller = _create_controller(
        DashboardSettings(
            auth=BasicAuthSettings(type="basic", algorithm="plaintext", users={"admin": User(password="admin")}),
            devserver={"enabled": True, "port": 5173},
        )
    )

    response = await controller(HttpRequest(path="/"), AsyncMock())

    assert response.status == 401
    _assert_security_headers(response.headers)


@pytest.mark.parametrize(
    "method, path, headers, status",
    [
        ("GET", "/", [], 200),
        ("HEAD", "/", [], 200),
        ("GET", "/", [(b"accept-encoding", b"gzip")], 200),
        ("GET", "/", [(b"if-none-match", b"*")], 304),
        ("GET", "/missing.js", [], 404),
        ("GET", "/..%2fsecret", [], 404),
        ("POST", "/", [(b"content-type", b"application/json")], 405),
    ],
)
async def test_static_assets_carry_security_headers(tmp_path, method, path, headers, status):
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>HARP</title>")
    (tmp_path / "index.html.gz").write_bytes(b"gzipped")
    controller = _create_controller()
    controller._ui_static_files = StaticFiles({"/": tmp_path})
    sent = []

    async def asgi_send(message):
        sent.append(message)

    scope = {"type": "http", "method": method, "path": path, "headers": headers}
    await controller(HttpRequest(HttpRequestAsgiBridge(scope, _connected)), asgi_send)

    start = next(message for message in sent if message["type"] == "http.response.start")
    assert start["status"] == status
    _assert_security_headers(CIMultiDict((k.decode(), v.decode()) for k, v in start["headers"]))


async def test_devserver_responses_get_no_content_security_policy():
    controller = _create_controller()
    controller._ui_devserver_proxy_controller = AsyncMock(return_value=HttpResponse(b"<html></html>"))

    response = await controller(HttpRequest(path="/"), AsyncMock())

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "same-origin"
    assert "content-security-policy" not in response.headers


async def test_a_stricter_policy_set_by_a_handler_is_kept():
    controller = _create_controller()
    controller._handle = AsyncMock(return_value=HttpResponse(b"", headers=INERT_BLOB_HEADERS))

    response = await controller(HttpRequest(path="/api/blobs/x"), AsyncMock())

    assert response.headers.getall("content-security-policy") == ["sandbox; default-src 'none'"]


async def test_an_unreadable_static_file_is_not_found_with_the_security_headers(tmp_path):
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>HARP</title>")
    (tmp_path / "index.html").chmod(0)
    controller = _create_controller()
    controller._ui_static_files = StaticFiles({"/": tmp_path})
    sent = []

    async def asgi_send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "path": "/", "headers": []}
    await controller(HttpRequest(HttpRequestAsgiBridge(scope, _connected)), asgi_send)

    assert sent[0]["status"] == 404
    _assert_security_headers(CIMultiDict((k.decode(), v.decode()) for k, v in sent[0]["headers"]))


async def _answer_with_sentry(monkeypatch, tmp_path, request, auth=None, **sentry):
    """What the dashboard the application builds answers, with the Sentry application loaded."""
    (tmp_path / "index.html").write_text("<!DOCTYPE html><title>HARP</title>")
    monkeypatch.setattr(DashboardController, "static_build_path", str(tmp_path))
    builder = ConfigurationBuilder(
        {
            "applications": ["http_client", "proxy", "storage", "dashboard", "harp_apps.contrib.sentry"],
            "storage": {"url": "sqlite+aiosqlite:///:memory:"},
            "dashboard": {"auth": auth or {"type": "none"}, "devserver": {"enabled": False}},
            "sentry": sentry,
        },
        use_default_applications=False,
    )
    # Bound, and not started: the errors of these tests are not for Sentry.
    monkeypatch.setattr("harp_apps.contrib.sentry.__app__.init_sentry", lambda *args, **kwargs: None)
    system = await builder.abuild_system(validate_dependencies=False)
    try:
        return await system.provider.get("dashboard.controller")(request, AsyncMock())
    finally:
        await system.dispose()


async def _policy_with_sentry(monkeypatch, tmp_path, **sentry):
    response = await _answer_with_sentry(monkeypatch, tmp_path, HttpRequest(path="/api/nope"), **sentry)
    return response.headers["content-security-policy"]


@pytest.mark.parametrize(
    "dsn, origin",
    [
        ("https://key:secret@sentry.example.com/1", "https://sentry.example.com"),
        ("http://key@sentry:9000/prefix/1", "http://sentry:9000"),
    ],
)
async def test_the_policy_lets_the_pages_connect_to_the_origin_of_the_sentry_dsn_only(
    monkeypatch, tmp_path, dsn, origin
):
    policy = await _policy_with_sentry(monkeypatch, tmp_path, dsn=dsn)

    assert policy == DASHBOARD_CSP.replace("connect-src 'self'", f"connect-src 'self' {origin}")


@pytest.mark.parametrize("dsn", [None, "", "https://key@sentry.example.com;script-src */1", "https://key@[::1]:9000/1"])
async def test_the_policy_is_unchanged_without_a_dsn_the_browser_can_use(monkeypatch, tmp_path, dsn):
    assert await _policy_with_sentry(monkeypatch, tmp_path, dsn=dsn) == DASHBOARD_CSP


async def test_the_policy_of_an_answer_to_no_login_does_not_name_the_sentry_origin(monkeypatch, tmp_path):
    auth = {"type": "basic", "algorithm": "plaintext", "users": {"admin": {"password": "admin"}}}

    response = await _answer_with_sentry(
        monkeypatch, tmp_path, HttpRequest(path="/next/"), auth, dsn="https://key@sentry.example.com/1"
    )

    assert response.status == 401
    assert response.headers["content-security-policy"] == DASHBOARD_CSP


@pytest.mark.parametrize("path", ["/next/", "/api/nope"])
async def test_signed_in_the_policy_names_the_sentry_origin(monkeypatch, tmp_path, path):
    auth = {"type": "basic", "algorithm": "plaintext", "users": {"admin": {"password": "admin"}}}
    request = HttpRequest(path=path, headers={"Authorization": "Basic YWRtaW46YWRtaW4="})

    response = await _answer_with_sentry(monkeypatch, tmp_path, request, auth, dsn="https://key@sentry.example.com/1")

    assert response.status != 401
    assert "connect-src 'self' https://sentry.example.com;" in response.headers["content-security-policy"]
