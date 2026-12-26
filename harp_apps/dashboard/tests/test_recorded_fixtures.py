"""
The pages of the dashboard being rebuilt are tested on recorded answers of the dashboard API: one file per route and
case, under ``harp_apps/dashboard/next/src/testing/fixtures/``. They are recorded here, through the whole application,
and a committed file that differs from what the API answers fails these tests.

``make fixtures`` writes them again (it sets ``UPDATE_DASHBOARD_FIXTURES``).
"""

import base64
import difflib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import pytest

import harp
from harp.config import ConfigurationBuilder
from harp.controllers import ProxyControllerResolver, RoutingController
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.dashboard.controllers import DashboardController, overview
from harp_apps.dashboard.settings import DashboardSettings
from harp_apps.dashboard.utils import dates
from harp_apps.janitor.worker import JanitorWorker
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.services import sql

from . import _recorded_dataset as dataset

FIXTURES = Path(__file__).parent.parent / "next" / "src" / "testing" / "fixtures"
UPDATE = "UPDATE_DASHBOARD_FIXTURES"
PORT = 4080
HEADER = "// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.\n"


@dataclass(frozen=True)
class Route:
    #: Directory of its fixtures.
    name: str
    #: The generated type of its successful answer, ``None`` for a stored body.
    type: str | None
    #: Query parameters the API takes as if they were not sent, and their value.
    defaults: tuple[tuple[str, str], ...] = ()


ROUTES = {
    ("GET", "/api/system"): Route("system/info", "System"),
    ("GET", "/api/system/proxy"): Route("system/proxy", "SystemProxy"),
    ("PUT", "/api/system/proxy"): Route("system/proxy.put", "SystemProxy"),
    ("GET", "/api/system/settings"): Route("system/settings", "SystemSettings"),
    ("GET", "/api/system/dependencies"): Route("system/dependencies", "SystemDependencies"),
    ("GET", "/api/system/storage"): Route("system/storage", "SystemStorage"),
    ("GET", "/api/overview"): Route("overview/history", "Overview", (("timeRange", "24h"),)),
    ("GET", "/api/overview/summary"): Route("overview/summary", "OverviewSummary"),
    ("GET", "/api/transactions"): Route("transactions/list", "TransactionList", (("page", "1"),)),
    ("GET", "/api/transactions/filters"): Route("transactions/filters", "TransactionFilters"),
    ("GET", "/api/transactions/{id}"): Route("transactions/detail", "Transaction"),
    ("PUT", "/api/transactions/{id}/flags/{flag}"): Route("transactions/flag.put", "TransactionFlagUpdate"),
    ("DELETE", "/api/transactions/{id}/flags/{flag}"): Route("transactions/flag.delete", "TransactionFlagUpdate"),
    ("GET", "/api/blobs/{id}"): Route("blobs/detail", None),
}


@dataclass(frozen=True)
class Case:
    name: str
    url: str
    status: int = 200
    #: What is sent, for a state-changing request.
    body: dict | None = None


def _proxy_update(action, endpoint="orders"):
    return {"endpoint": endpoint, "action": action, "index": 0}


_FLAG = f"/api/transactions/{dataset.BINARY}/flags"
_UNKNOWN = "txUnknown".ljust(27, "0")

#: Recorded on the seeded dataset, in this order: the state-changing ones come last and leave the data as they found it.
SEEDED = {
    ("GET", "/api/system"): [Case("success", "/api/system")],
    ("GET", "/api/system/proxy"): [Case("success", "/api/system/proxy")],
    ("GET", "/api/system/settings"): [Case("success", "/api/system/settings")],
    ("GET", "/api/system/dependencies"): [Case("success", "/api/system/dependencies")],
    ("GET", "/api/system/storage"): [Case("success", "/api/system/storage")],
    ("GET", "/api/overview"): [
        Case("success", "/api/overview"),
        Case("last-7-days", "/api/overview?timeRange=7d"),
        Case("endpoint-orders", "/api/overview?endpoint=orders"),
        Case("invalid-parameter", "/api/overview?timeRange=1w", 400),
    ],
    ("GET", "/api/overview/summary"): [Case("success", "/api/overview/summary")],
    ("GET", "/api/transactions"): [
        Case("success", "/api/transactions"),
        Case("invalid-parameter", "/api/transactions?page=nope", 400),
    ],
    ("GET", "/api/transactions/filters"): [
        Case("success", "/api/transactions/filters"),
        # the sidebar with a selection
        Case("selected", "/api/transactions/filters?endpoint=orders&status=5xx&tag=env%3Astaging&tpdexmin=50"),
        Case("invalid-parameter", "/api/transactions/filters?tag=env", 400),
    ],
    ("GET", "/api/transactions/{id}"): [
        *(Case(name, f"/api/transactions/{id}") for name, id in dataset.TRANSACTIONS.items()),
        Case("not-found", f"/api/transactions/{_UNKNOWN}", 404),
    ],
    ("GET", "/api/blobs/{id}"): [
        *(Case(name, f"/api/blobs/{blob.id}") for name, blob in dataset.BLOBS.items()),
        Case("not-found", f"/api/blobs/{dataset.MISSING_BLOB_ID}", 404),
    ],
    ("PUT", "/api/transactions/{id}/flags/{flag}"): [
        Case("success", f"{_FLAG}/favorite"),
        Case("not-found", f"/api/transactions/{_UNKNOWN}/flags/favorite", 404),
        Case("invalid-parameter", f"{_FLAG}/unknown", 400),
    ],
    ("DELETE", "/api/transactions/{id}/flags/{flag}"): [
        Case("success", f"{_FLAG}/favorite"),
        Case("not-found", f"/api/transactions/{_UNKNOWN}/flags/favorite", 404),
        Case("invalid-parameter", f"{_FLAG}/unknown", 400),
    ],
    ("PUT", "/api/system/proxy"): [
        # no ``invalid-parameter``: its message quotes the validation library, version included
        Case("not-found", "/api/system/proxy", 404, _proxy_update("down", "unknown")),
        Case("success", "/api/system/proxy", body=_proxy_update("down")),
        Case("checking", "/api/system/proxy", body=_proxy_update("checking")),
        Case("up", "/api/system/proxy", body=_proxy_update("up")),
    ],
}

#: Recorded on an instance without endpoint nor traffic.
EMPTY = {
    ("GET", path): [Case("empty", path)]
    for path in (
        "/api/system/proxy",
        "/api/system/storage",
        "/api/overview",
        "/api/overview/summary",
        "/api/transactions",
        "/api/transactions/filters",
    )
}


# What depends on the machine or on the build, replaced by fixed values: these, and nothing else.
FIXED_SYSTEM = {
    "version": "1.2.3",
    "revision": "abcdef0",
    "update": {
        "enabled": True,
        "current": "1.2.3",
        "latest": "2.0.0",
        "latest_patch": "1.2.4",
        "checked_at": "2026-10-01T12:00:00+00:00",
    },
}
FIXED_DEPENDENCIES = {"python": {"harp-proxy": "1.2.3", "httpx": "0.28.0", "pydantic": "2.12.0"}}
FIXED_DATABASE_URL = "sqlite+aiosqlite:///harp.db"


def _replaced(answer: dict, fixed: dict) -> dict:
    """``answer`` with the values of ``fixed``, which must be of keys it has: a renamed field is not papered over."""
    for key, value in fixed.items():
        assert key in answer, f"{key!r} is normalised but not answered"
        if isinstance(value, dict):
            assert answer[key] is not None and answer[key].keys() == value.keys(), f"the keys of {key!r} changed"
    return {**answer, **fixed}


def _normalized(route: Route, answer: dict) -> dict:
    match route.name:
        case "system/info":
            return _replaced(answer, FIXED_SYSTEM)
        case "system/dependencies":
            assert answer.keys() == FIXED_DEPENDENCIES.keys()
            return FIXED_DEPENDENCIES
        case "system/settings":
            return {**answer, "storage": _replaced(answer["storage"], {"url": FIXED_DATABASE_URL})}
    return answer


class _FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return dataset.NOW


@pytest.fixture(autouse=True)
def stable_environment(monkeypatch, tmp_path):
    for module in (dates, overview, sql):
        monkeypatch.setattr(module, "datetime", _FrozenDatetime)
    monkeypatch.setattr(harp, "DEBUG", False)

    # nothing runs on its own: no health probe on the network, no sampling of the storage
    async def never(self):
        pass

    monkeypatch.setattr(Remote, "check_forever", never)
    monkeypatch.setattr(JanitorWorker, "run", never)
    monkeypatch.chdir(tmp_path)  # the database is a relative path, the same everywhere
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(DashboardController, "static_build_path", str(tmp_path))


@pytest.fixture
async def boot():
    systems = []

    async def _boot(database, endpoints):
        builder = ConfigurationBuilder(use_default_applications=False)
        for app in ("http_client", "proxy", "storage", "janitor", "dashboard"):
            builder.applications.add(app)
        builder.add_values(
            {
                "storage": {"url": f"sqlite+aiosqlite:///{database}", "migrate": True},
                "janitor": {"period": 600},
                "dashboard": {"auth": {"type": "none"}, "devserver": {"enabled": False}},
                "proxy": {"endpoints": endpoints},
            }
        )
        system = await builder.abuild_system(validate_dependencies=False)
        systems.append(system)
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        return system, client

    yield _boot

    for system in systems:
        await system.dispose()


def _render(method: str, route: Route, case: Case, response: dict) -> str:
    content_type = dict(response["headers"])[b"content-type"].decode()
    request = {"method": method, "url": case.url}
    if case.body is not None:
        request["body"] = case.body
    recorded = {"request": request, "status": response["status"], "contentType": content_type}

    if route.type is None and response["status"] == 200:
        # a stored body, whatever its format
        try:
            recorded["text"] = response["body"].decode()
        except UnicodeDecodeError:
            recorded["base64"] = base64.b64encode(response["body"]).decode()
        type_ = "RecordedBlob"
    else:
        answer = json.loads(response["body"])
        if response["status"] == 200:
            recorded["body"] = _normalized(route, answer)
            type_ = f"Recorded<Apps.Dashboard.{route.type}>"
        else:
            recorded["body"] = answer
            type_ = "Recorded<Apps.Dashboard.ApiError>"

    return f"{HEADER}export default {json.dumps(recorded, indent=2, ensure_ascii=False)} satisfies {type_};\n"


async def _record_cases(client, cases: dict) -> dict[str, str]:
    fixtures = {}
    for (method, path), route_cases in cases.items():
        route = ROUTES[method, path]
        for case in route_cases:
            response = await _request(client, method, case.url, case.body)
            assert response["status"] == case.status, (method, case.url, response["body"])
            fixtures[f"{route.name}/{case.name}.ts"] = _render(method, route, case, response)
    return fixtures


async def _request(client, method, url, body=None):
    headers = None if method == "GET" else [(b"content-type", b"application/json")]
    content = b"" if body is None else json.dumps(body).encode()
    return await client.http_request(method, url, headers=headers, body=content, port=PORT)


async def _check_defaults(client):
    """What a route declares to be a default changes nothing to its answer."""
    for (method, path), route in ROUTES.items():
        if route.defaults:
            explicit = await _request(client, method, f"{path}?{urlencode(route.defaults)}")
            assert explicit["body"] == (await _request(client, method, path))["body"], (path, route.defaults)


async def _record_internal_errors(client, monkeypatch) -> dict[str, str]:
    """What every route answers when it fails: the same envelope, from the error handling of the application."""

    async def fail(self, request):
        raise RuntimeError("provoked by the recording")

    with monkeypatch.context() as patch:
        patch.setattr(RoutingController, "__call__", fail)
        return await _record_cases(
            client,
            {
                (method, path): [
                    Case("internal-error", success.url, 500, success.body)
                    for success in [next(case for case in SEEDED[method, path] if case.status == 200)]
                ]
                for method, path in ROUTES
            },
        )


def _routes_module() -> str:
    routes = {
        route.name: {
            "method": method.lower(),
            "path": re.sub(r"\{(\w+)\}", r":\1", path),
            "defaults": dict(route.defaults),
        }
        for (method, path), route in ROUTES.items()
    }
    return f"{HEADER}export default {json.dumps(routes, indent=2)} as const;\n"


@pytest.fixture
async def recorded(boot, monkeypatch) -> dict[str, str]:
    """Every fixture file, by its path under :data:`FIXTURES`."""
    system, client = await boot("harp.db", dataset.ENDPOINTS)
    await dataset.seed(system)
    await _check_defaults(client)
    fixtures = {"routes.ts": _routes_module(), **await _record_cases(client, SEEDED)}
    fixtures |= await _record_internal_errors(client, monkeypatch)

    _, client = await boot("empty.db", [])
    fixtures |= await _record_cases(client, EMPTY)
    return fixtures


async def _served_routes(system) -> set[tuple[str, str]]:
    """The routes of the dashboard API, as its router holds them. ``/metrics`` is not one: it is no JSON API."""
    settings = system.provider.get(DashboardSettings)
    controller = system.provider.get(ProxyControllerResolver).resolve_by_port(settings.port)
    return {(method, route.path.rstrip("/") or "/") for route in controller.router.routes() for method in route.methods}


async def test_every_route_of_the_router_has_fixtures(boot):
    system, client = await boot("harp.db", [])

    assert await _served_routes(system) == set(ROUTES), (
        "A route has no fixtures, or fixtures have no route: update ROUTES and SEEDED, then run `make fixtures`."
    )
    assert set(SEEDED) == set(ROUTES)


async def test_an_unknown_path_is_not_a_route(boot):
    _, client = await boot("harp.db", [])

    assert (await client.http_request("GET", "/api/unknown", port=PORT))["status"] == 404


def _differences(recorded: dict[str, str], committed: dict[str, str]) -> list[str]:
    differences = [f"missing: {path}" for path in sorted(recorded.keys() - committed.keys())]
    differences += [f"nothing records it anymore: {path}" for path in sorted(committed.keys() - recorded.keys())]
    for path in sorted(recorded.keys() & committed.keys()):
        if recorded[path] != committed[path]:
            lines = difflib.unified_diff(
                committed[path].splitlines(),
                recorded[path].splitlines(),
                f"committed/{path}",
                f"api/{path}",
                lineterm="",
            )
            differences.append("\n".join(lines))
    return differences


def _committed() -> dict[str, str]:
    return {
        path.relative_to(FIXTURES).as_posix(): path.read_bytes().decode()
        for path in FIXTURES.rglob("*")
        if path.is_file()
    }


def _write(recorded: dict[str, str]):
    for path in _committed().keys() - recorded.keys():
        (FIXTURES / path).unlink()
    for path, content in recorded.items():
        (FIXTURES / path).parent.mkdir(parents=True, exist_ok=True)
        (FIXTURES / path).write_bytes(content.encode())


async def test_the_committed_fixtures_are_what_the_api_answers(recorded):
    if os.environ.get(UPDATE):
        _write(recorded)

    differences = _differences(recorded, _committed())

    if differences:
        pytest.fail(
            f"The fixtures of {FIXTURES} are not what the API answers. Run `make fixtures`, review and commit.\n\n"
            + "\n".join(differences),
            pytrace=False,
        )


async def test_every_route_has_a_success_and_an_error(recorded):
    for route in ROUTES.values():
        cases = [content for path, content in recorded.items() if path.startswith(f"{route.name}/")]
        statuses = {int(re.search(r'"status": (\d+)', content)[1]) for content in cases}

        assert 200 in statuses and any(status >= 400 for status in statuses), route.name


async def test_every_blob_a_recorded_transaction_refers_to_is_recorded(recorded):
    referred = {
        blob_id
        for path, content in recorded.items()
        if path.startswith("transactions/")
        for blob_id in re.findall(r'"(?:headers|body)": "([0-9a-f]{40})"', content)
    }
    served = {blob.id for blob in dataset.BLOBS.values()} | {dataset.MISSING_BLOB_ID}

    assert referred <= served and referred
