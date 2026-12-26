"""The two frontend builds the dashboard serves: the current one at ``/``, the one being rebuilt at ``/next/``."""

import asyncio
import shutil
from base64 import b64encode
from typing import cast
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import AsyncClient
from multidict import CIMultiDict

from harp.asgi.bridge.requests import HttpRequestAsgiBridge
from harp.errors import ConfigurationError
from harp.http import AlreadyHandledHttpResponse, HttpRequest, HttpResponse
from harp_apps.dashboard.controllers import DashboardController
from harp_apps.dashboard.settings import DashboardSettings
from harp_apps.storage.types import IStorage

from .._mixins import no_sub_controllers

CURRENT, NEXT = b"<title>current</title>", b"<title>next</title>"


@pytest.fixture
def builds(tmp_path, monkeypatch):
    for name, attribute, index in (("web", "static_build_path", CURRENT), ("web_next", "next_build_path", NEXT)):
        (tmp_path / name / "assets").mkdir(parents=True)
        (tmp_path / name / "index.html").write_bytes(index)
        (tmp_path / name / "assets" / f"{name}-Cp_PamlM.js").write_bytes(index)
        (tmp_path / name / "assets" / f"{name}-Cp_PamlM.js.br").write_bytes(b"brotli")
        monkeypatch.setattr(DashboardController, attribute, str(tmp_path / name), raising=False)
    return tmp_path


def create_controller(*, auth=None, devserver=None):
    return DashboardController(
        storage=cast(IStorage, Mock(spec=IStorage)),
        settings=DashboardSettings.from_dict(
            {"auth": auth or {"type": "none"}, "devserver": devserver or {"enabled": False}}
        ),
        http_client=Mock(spec=AsyncClient),
        **no_sub_controllers(),
    )


async def _connected():
    """The ASGI receive of a client that stays."""
    await asyncio.Event().wait()


async def get(controller, path, *, method="GET", headers=None):
    """The status, headers and body a client gets, whether the controller returns them or writes them to the server."""
    sent = []

    async def asgi_send(message):
        sent.append(message)

    raw_headers = [(name.encode(), value.encode()) for name, value in (headers or {}).items()]
    scope = {"type": "http", "method": method, "path": path, "headers": raw_headers}
    response = await controller(HttpRequest(HttpRequestAsgiBridge(scope, _connected)), asgi_send)
    if not isinstance(response, AlreadyHandledHttpResponse):
        return response.status, CIMultiDict(response.headers), response.body
    start, *bodies = sent
    return (
        start["status"],
        CIMultiDict((name.decode(), value.decode()) for name, value in start["headers"]),
        b"".join(message["body"] for message in bodies),
    )


@pytest.mark.parametrize("path", ["/next", "/next/", "/next/index.html", "/next/transactions/2HxyZ"])
async def test_the_next_build_is_served_under_its_prefix(builds, path):
    status, _, body = await get(create_controller(), path)

    assert (status, body) == (200, NEXT)


@pytest.fixture
def behind_devserver(builds):
    """A controller whose development server, of the current dashboard, answers ``vite``."""
    controller = create_controller(devserver={"enabled": True, "port": 5173})
    controller._ui_devserver_proxy_controller = AsyncMock(return_value=HttpResponse(b"vite"))
    return controller


@pytest.mark.parametrize("path", ["/next", "/next/", "/next/transactions", "/%6eext/"])
async def test_the_next_build_is_served_beside_the_development_server(behind_devserver, path):
    status, _, body = await get(behind_devserver, path)

    assert (status, body) == (200, NEXT)


@pytest.mark.parametrize("path", ["/", "/transactions", "/nextfoo", "/src/main.tsx"])
async def test_everything_else_goes_to_the_development_server(behind_devserver, path):
    status, _, body = await get(behind_devserver, path)

    assert (status, body) == (200, b"vite")


@pytest.mark.parametrize("path", ["/", "/next/"])
async def test_the_development_server_leaves_both_builds_without_a_content_security_policy(behind_devserver, path):
    status, headers, _ = await get(behind_devserver, path)

    assert status == 200
    assert "content-security-policy" not in headers


#: What each build must answer alike, whatever comes after its prefix.
ALIKE = [
    pytest.param("GET", "/", {}, 200, id="index"),
    pytest.param("HEAD", "/", {}, 200, id="head"),
    pytest.param("GET", "/transactions/2HxyZ", {}, 200, id="deep-link"),
    pytest.param("GET", "/", {"if-none-match": "*"}, 304, id="not-modified"),
    pytest.param("GET", "/assets/{build}-Cp_PamlM.js", {}, 200, id="hashed-asset"),
    pytest.param("GET", "/assets/{build}-Cp_PamlM.js", {"accept-encoding": "br"}, 200, id="compressed-asset"),
    pytest.param("GET", "/assets/{build}-Cp_PamlM.js.br", {}, 404, id="compressed-sibling"),
    pytest.param("GET", "/assets/gone-12345678.js", {}, 404, id="missing-asset"),
    pytest.param("GET", "/..%2fsecret.txt", {}, 404, id="traversal"),
    pytest.param("POST", "/", {"content-type": "application/json"}, 405, id="method"),
    pytest.param("POST", "/", {}, 415, id="not-json"),
    pytest.param("POST", "/", {"sec-fetch-site": "cross-site"}, 403, id="cross-site"),
]

BASIC = {"type": "basic", "algorithm": "plaintext", "users": {"admin": {"password": "admin"}}}


async def get_both(controller, path, **kwargs):
    """The answers to a path in the current build and in the next one, without what differs between two files."""
    answers = []
    for build, prefix in (("web", ""), ("web_next", "/next")):
        status, headers, body = await get(controller, prefix + path.format(build=build), **kwargs)
        for name in ("etag", "last-modified", "content-length"):
            headers.pop(name, None)
        answers.append((status, headers, body.replace(b"current", b"next")))
    return answers


@pytest.mark.parametrize("method, path, headers, status", ALIKE)
async def test_both_builds_answer_alike(builds, method, path, headers, status):
    current, next_ = await get_both(create_controller(), path, method=method, headers=headers)

    assert next_ == current
    assert next_[0] == status
    assert "content-security-policy" in next_[1]


@pytest.mark.parametrize("method, path, headers, _", ALIKE)
@pytest.mark.parametrize("authorization", [None, "Basic " + b64encode(b"admin:wrong").decode()])
async def test_both_builds_ask_for_the_login(builds, method, path, headers, _, authorization):
    if authorization:
        headers = {**headers, "authorization": authorization}

    current, next_ = await get_both(create_controller(auth=BASIC), path, method=method, headers=headers)

    assert next_ == current
    assert next_[0] == 401
    assert next_[1]["www-authenticate"] == 'Basic realm="Harp Dashboard"'
    assert NEXT not in next_[2]


async def test_the_login_of_the_dashboard_opens_the_next_build(builds):
    headers = {"authorization": "Basic " + b64encode(b"admin:admin").decode()}

    status, _, body = await get(create_controller(auth=BASIC), "/next/", headers=headers)

    assert (status, body) == (200, NEXT)


async def test_the_next_build_asks_for_the_login_beside_the_development_server(builds):
    status, headers, _ = await get(
        create_controller(auth=BASIC, devserver={"enabled": True, "port": 5173}), "/next/index.html"
    )

    assert status == 401
    assert headers["www-authenticate"].startswith("Basic")


@pytest.mark.parametrize(
    "path, status, body",
    [
        ("/", 200, CURRENT),
        ("/nextfoo", 200, CURRENT),
        ("/%6eext/", 200, NEXT),
        ("/next%2findex.html", 200, NEXT),
        ("/next/api/system", 200, NEXT),
        ("/next/metrics", 200, NEXT),
        ("/next/../index.html", 404, b"Not found."),
        ("/next/%2e%2e/index.html", 404, b"Not found."),
        ("/next/..%2fweb/index.html", 404, b"Not found."),
        ("/next/..%2f..%2fweb/index.html", 404, b"Not found."),
        ("/..%2fweb_next/index.html", 404, b"Not found."),
        ("/assets/../next/index.html", 404, b"Not found."),
        ("/next//index.html", 404, b"Not found."),
        ("/next/%252e%252e/index.html", 404, b"Not found."),
        ("/next/..%5cweb%5cindex.html", 404, b"Not found."),
        ("/next/assets/web-Cp_PamlM.js", 404, b"Not found."),
        ("/assets/web_next-Cp_PamlM.js", 404, b"Not found."),
    ],
)
async def test_each_path_belongs_to_one_build(builds, path, status, body):
    answered, _, content = await get(create_controller(), path)

    assert (answered, content) == (status, body)


@pytest.mark.parametrize("path", ["/api/next", "/api/next/", "/api/unknown"])
async def test_the_api_is_never_a_page(builds, path):
    status, headers, _ = await get(create_controller(), path)

    assert status == 404
    assert headers["content-type"] == "application/json"


@pytest.mark.parametrize("devserver", [None, {"enabled": True, "port": 5173}])
@pytest.mark.parametrize("left", [[], [".gitkeep"], None])
async def test_without_a_next_build_its_paths_are_not_found(builds, caplog, left, devserver):
    shutil.rmtree(builds / "web_next")
    if left is not None:
        (builds / "web_next").mkdir()
        for name in left:
            (builds / "web_next" / name).touch()

    controller = create_controller(devserver=devserver)

    for path in ("/next", "/next/", "/next/index.html", "/next/transactions", "/next/assets/web_next-Cp_PamlM.js"):
        assert (await get(controller, path))[::2] == (404, b"Not found.")
    if not devserver:
        assert (await get(controller, "/"))[::2] == (200, CURRENT)
    assert caplog.records == []


async def test_the_current_build_is_still_required(builds):
    shutil.rmtree(builds / "web")

    with pytest.raises(ConfigurationError):
        create_controller()


@pytest.mark.parametrize(
    "devserver, serves",
    [(None, "api+static"), ({"enabled": True, "port": 5173}, "api+devserver")],
)
def test_the_controller_says_what_serves_the_root(builds, devserver, serves):
    assert repr(create_controller(devserver=devserver)) == f"DashboardController({serves})"
