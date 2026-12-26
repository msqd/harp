"""
The pages of the dashboard being rebuilt are tested on recorded answers of the dashboard API: one file per route and
case, under ``harp_apps/dashboard/next/src/testing/fixtures/``. They are recorded here, through the whole application,
and a committed file that differs from what the API answers fails these tests.

``make fixtures`` writes them again (it sets ``UPDATE_DASHBOARD_FIXTURES``).
"""

import base64
import difflib
import json
import logging
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import pytest

import harp
from harp.config import ConfigurationBuilder
from harp.controllers import RoutingController
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.dashboard.controllers import DashboardController, overview
from harp_apps.dashboard.controllers import system as system_controller
from harp_apps.dashboard.utils import dates
from harp_apps.janitor.worker import JanitorWorker
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage import __app__ as storage_application
from harp_apps.storage.services import sql
from harp_apps.update_check import service as update_service

from . import _recorded_dataset as dataset
from ._routes import router_routes

FIXTURES = Path(__file__).parent.parent / "next" / "src" / "testing" / "fixtures"
UPDATE = "UPDATE_DASHBOARD_FIXTURES"
PORT = 4080
#: A rate other than the default, for a page to show.
SAMPLING = {"rate": 0.25}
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


#: The flag routes of a row of the list without the flag, and of one with it.
_FLAG = f"/api/transactions/{dataset.BINARY}/flags"
_FLAGGED = f"/api/transactions/{dataset.SUCCESS}/flags"
_UNKNOWN = "txUnknown".ljust(27, "0")

#: Recorded on the seeded dataset, in this order: the state-changing ones come last, nothing reads the data after them.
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
        Case("page-2", "/api/transactions?page=2"),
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
        Case("already-flagged", f"{_FLAGGED}/favorite"),
        Case("not-found", f"/api/transactions/{_UNKNOWN}/flags/favorite", 404),
        Case("invalid-parameter", f"{_FLAG}/unknown", 400),
    ],
    ("DELETE", "/api/transactions/{id}/flags/{flag}"): [
        Case("success", f"{_FLAGGED}/favorite"),
        Case("not-flagged", f"{_FLAG}/favorite"),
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


# What depends on the machine or on the build: the version and the revision of HARP are set to these, and the two
# answers below are replaced in what is recorded. Nothing else is.
VERSION, REVISION = "1.2.3", "abcdef0"
FIXED_DEPENDENCIES = {"python": {"harp-proxy": VERSION, "httpx": "0.28.0", "pydantic": "2.12.0"}}
FIXED_DATABASE_URL = "sqlite+aiosqlite:///harp.db"

#: The releases the package index lists, per state of the update check.
NEWER_RELEASES = ("1.2.3", "1.2.4", "2.0.0")
NO_NEWER_RELEASE = ("1.2.3",)

#: A server nothing listens to: its url only tells that the storage is not a development one.
PRODUCTION_STORAGE = {"url": "postgresql+asyncpg://harp@127.0.0.1:1/harp", "migrate": False}


def _replaced(answer: dict, fixed: dict) -> dict:
    """``answer`` with the values of ``fixed``, which must be of keys it has: a renamed field is not papered over."""
    for key, value in fixed.items():
        assert key in answer, f"{key!r} is normalised but not answered"
        if isinstance(value, dict):
            assert answer[key] is not None and answer[key].keys() == value.keys(), f"the keys of {key!r} changed"
    return {**answer, **fixed}


def _normalized(route: Route, answer: dict) -> dict:
    match route.name:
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
    for module in (dates, overview, sql, update_service):
        monkeypatch.setattr(module, "datetime", _FrozenDatetime)
    monkeypatch.setattr(harp, "DEBUG", False)
    monkeypatch.setattr(system_controller, "__version__", VERSION)
    monkeypatch.setattr(system_controller, "__revision__", REVISION)
    monkeypatch.setattr(update_service, "__version__", VERSION)
    monkeypatch.delenv(update_service.ENV_DISABLE, raising=False)

    # nothing runs on its own: no health probe on the network, no sampling of the storage
    async def never(self):
        pass

    monkeypatch.setattr(Remote, "check_forever", never)
    monkeypatch.setattr(update_service.UpdateCheck, "run", never)
    monkeypatch.setattr(JanitorWorker, "run", never)
    monkeypatch.chdir(tmp_path)  # the database is a relative path, the same everywhere
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(DashboardController, "static_build_path", str(tmp_path))


@pytest.fixture
async def boot():
    systems = []

    async def _boot(database, endpoints, *, auth=None, storage=None, janitor=True):
        builder = ConfigurationBuilder(use_default_applications=False)
        for app in ("http_client", "proxy", "storage", "janitor", "dashboard", "update_check"):
            if janitor or app != "janitor":
                builder.applications.add(app)
        builder.add_values(
            {
                "storage": storage or {"url": f"sqlite+aiosqlite:///{database}", "migrate": True, "sampling": SAMPLING},
                **({"janitor": {"period": 600}} if janitor else {}),
                "dashboard": {"auth": auth or {"type": "none"}, "devserver": {"enabled": False}},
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


async def _record_cases(client, cases: dict, *, headers=()) -> dict[str, str]:
    fixtures = {}
    for (method, path), route_cases in cases.items():
        route = ROUTES[method, path]
        for case in route_cases:
            response = await _request(client, method, case.url, case.body, headers=headers)
            assert response["status"] == case.status, (method, case.url, response["body"])
            fixtures[f"{route.name}/{case.name}.ts"] = _render(method, route, case, response)
    return fixtures


def _signed_in() -> list[tuple[bytes, bytes]]:
    credentials = base64.b64encode(f"{dataset.USER}:{dataset.PASSWORD}".encode())
    return [(b"authorization", b"Basic " + credentials)]


async def _request(client, method, url, body=None, *, headers=()):
    headers = [*headers, *([] if method == "GET" else [(b"content-type", b"application/json")])]
    content = b"" if body is None else json.dumps(body).encode()
    return await client.http_request(method, url, headers=headers, body=content, port=PORT)


async def _check_defaults(client, headers):
    """What a route declares to be a default changes nothing to its answer."""
    for (method, path), route in ROUTES.items():
        if route.defaults:
            explicit = await _request(client, method, f"{path}?{urlencode(route.defaults)}", headers=headers)
            implicit = await _request(client, method, path, headers=headers)
            assert explicit["status"] == 200 and explicit["body"] == implicit["body"], (path, route.defaults)


async def _record_internal_errors(client, monkeypatch, *, headers) -> dict[str, str]:
    """What every route answers when it fails: the same envelope, from the error handling of the application."""

    async def fail(self, request):
        raise RuntimeError("provoked by the recording")

    # the errors logged are the ones provoked here
    with monkeypatch.context() as patch, _silenced(logging.ERROR):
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
            headers=headers,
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


async def _nothing(event):
    pass


async def _check_for_updates(update_check, releases, monkeypatch):
    """The update check of the application, on a package index listing ``releases``."""

    async def fetch(client, url):
        return {"releases": {release: [{}] for release in releases}}

    monkeypatch.setattr(update_service, "_fetch", fetch)
    await update_check.check()


def _system_info(case: str) -> dict:
    return {("GET", "/api/system"): [Case(case, "/api/system")]}


@contextmanager
def _silenced(level: int):
    """No log up to ``level``: what a recording logs would bury the failure of a test."""
    previous = logging.root.manager.disable
    logging.disable(level)
    try:
        yield
    finally:
        logging.disable(previous)


@pytest.fixture
async def recorded(boot, monkeypatch) -> dict[str, str]:
    """Every fixture file, by its path under :data:`FIXTURES`."""
    with _silenced(logging.WARNING):
        return await _record(boot, monkeypatch)


async def _record(boot, monkeypatch) -> dict[str, str]:
    basic = {"type": "basic", "algorithm": "plaintext", "users": {dataset.USER: dataset.PASSWORD}}
    system, client = await boot("harp.db", dataset.ENDPOINTS, auth=basic)
    await dataset.seed(system)
    update_check, headers = system.provider.get(update_service.UpdateCheck), _signed_in()

    await _check_defaults(client, headers)
    with monkeypatch.context() as patch:
        patch.setenv(update_service.ENV_DISABLE, "1")
        fixtures = await _record_cases(client, _system_info("update-disabled"), headers=headers)
    fixtures |= await _record_cases(client, _system_info("never-checked"), headers=headers)
    await _check_for_updates(update_check, NEWER_RELEASES, monkeypatch)
    fixtures |= {"routes.ts": _routes_module(), **await _record_cases(client, SEEDED, headers=headers)}
    fixtures |= await _record_internal_errors(client, monkeypatch, headers=headers)
    await _check_for_updates(update_check, NO_NEWER_RELEASE, monkeypatch)
    fixtures |= await _record_cases(client, _system_info("up-to-date"), headers=headers)
    for case, releases in (("patch-only", ("1.2.4",)), ("release-only", ("2.0.0",))):
        await _check_for_updates(update_check, NO_NEWER_RELEASE + releases, monkeypatch)
        fixtures |= await _record_cases(client, _system_info(case), headers=headers)

    _, client = await boot("empty.db", [])
    fixtures |= await _record_cases(client, EMPTY)
    fixtures |= await _record_cases(client, _system_info("anonymous"))

    with monkeypatch.context() as patch:
        # No server there to connect to, and the answer recorded reads the settings alone. Without the janitor, which
        # waits for the storage.
        patch.setattr(storage_application, "_boot_storage", _nothing)
        system, client = await boot(None, [], auth=basic, storage=PRODUCTION_STORAGE, janitor=False)
    await _check_for_updates(system.provider.get(update_service.UpdateCheck), NEWER_RELEASES, monkeypatch)
    fixtures |= await _record_cases(client, _system_info("production"), headers=headers)
    return fixtures


async def test_every_route_of_the_router_has_fixtures(boot):
    system, _ = await boot("harp.db", [])

    assert router_routes(system)[1] == set(ROUTES), (
        "A route has no fixtures, or fixtures have no route: update ROUTES and SEEDED, then run `make fixtures`."
    )
    assert set(SEEDED) == set(ROUTES)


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


def _symbolic_links(root: Path) -> list[Path]:
    return [path for path in root.rglob("*") if path.is_symlink()]


def _committed(root: Path) -> dict[str, str]:
    """Every file of ``root``, whatever it holds: what is no text is read all the same, to be reported as different."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes().decode(errors="replace")
        for path in root.rglob("*")
        if path.is_file() and not path.is_symlink()
    }


def _write(recorded: dict[str, str], root: Path):
    # first, so that nothing is written through one
    for link in _symbolic_links(root):
        link.unlink()
    for path in _committed(root).keys() - recorded.keys():
        (root / path).unlink()
    for path, content in recorded.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(content.encode())


def _check(recorded: dict[str, str], root: Path) -> list[str]:
    """How the files of ``root`` differ from ``recorded``, writing them first when ``make fixtures`` asks to."""
    if os.environ.get(UPDATE) == "1":
        _write(recorded, root)
    links = [f"symbolic link: {link.relative_to(root).as_posix()}" for link in _symbolic_links(root)]
    return links + _differences(recorded, _committed(root))


async def test_the_committed_fixtures_are_what_the_api_answers(recorded):
    differences = _check(recorded, FIXTURES)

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


def _body(recorded: dict[str, str], path: str) -> dict:
    """The answer recorded in the fixture at ``path``."""
    exported = recorded[path].partition("export default ")[2]
    return json.loads(exported.rpartition(" satisfies ")[0])["body"]


PROXIED = ["request", "forwarded-request", "response"]

#: The messages the proxy records, by the case of a transaction: as observed on a running server.
MESSAGES = {
    "success": PROXIED,
    "binary": PROXIED,
    "http-4xx": PROXIED,
    "http-5xx": PROXIED,
    "missing-blob": PROXIED,
    # answered by the cache: nothing is forwarded
    "cached": ["request", "response"],
    "network-error": ["request", "forwarded-request", "error"],
    "in-progress": ["request", "forwarded-request"],
    "abandoned": ["request", "forwarded-request"],
    "long": PROXIED,
}


async def test_the_transactions_carry_the_messages_the_proxy_records(recorded):
    for case, kinds in MESSAGES.items():
        messages = _body(recorded, f"transactions/detail/{case}.ts")["messages"]

        assert [message["kind"] for message in messages] == kinds, case
        for message in messages:
            # the forwarded request is recorded without its body, every other message with headers and body
            assert "headers" in message and ("body" in message) == (message["kind"] != "forwarded-request"), case


async def test_the_cached_transaction_is_recorded_as_the_cache_answers(recorded):
    transaction = _body(recorded, "transactions/detail/cached.ts")
    headers = transaction["messages"][-1]["headers"]

    assert transaction["extras"]["cached"] and transaction["extras"]["remote"]
    assert any(
        headers in content and "x-cache: HIT" in content and "age: " in content
        for path, content in recorded.items()
        if path.startswith("blobs/")
    )


async def test_the_list_has_a_second_page(recorded):
    first, second = (_body(recorded, f"transactions/list/{case}.ts") for case in ("success", "page-2"))
    counts = (first["total"], first["pages"], first["inProgress"], len(first["items"]))

    assert len(set(counts)) == len(counts), counts
    assert first["pages"] == 2 and len(first["items"]) == first["perPage"]
    assert len(second["items"]) == first["total"] - first["perPage"]
    # the cases a page has to show are on top, the ordinary traffic after them
    assert {item["id"] for item in first["items"]} >= set(dataset.TRANSACTIONS.values()) - {dataset.IN_PROGRESS}


async def test_flag_calls_are_recorded_for_a_flagged_and_an_unflagged_row_of_the_list(recorded):
    rows = _body(recorded, "transactions/list/success.ts")["items"]
    flagged = {row["id"]: bool(row["extras"]["flags"]) for row in rows}

    for method in ("put", "delete"):
        urls = (
            re.search(r'"url": "/api/transactions/(\w+)/flags/', content)[1]
            for path, content in recorded.items()
            if path.startswith(f"transactions/flag.{method}/") and '"status": 200' in content
        )
        assert {flagged[id] for id in urls} == {True, False}, method


async def test_the_system_is_recorded_signed_in_in_each_update_state_and_in_production(recorded):
    cases = ("success", "up-to-date", "never-checked", "production")
    newer, current, unchecked, production = (_body(recorded, f"system/info/{case}.ts") for case in cases)

    assert newer["user"] and newer["update"]["latest"] and newer["update"]["latest_patch"]
    assert current["update"]["latest"] is None and current["update"]["checked_at"]
    assert unchecked["update"] == {**current["update"], "checked_at": None} and unchecked["update"]["enabled"]
    assert newer["development_only_settings"] and production["development_only_settings"] == []
    assert _body(recorded, "system/info/anonymous.ts")["user"] is None


async def test_the_system_is_recorded_without_an_update_check_and_with_each_kind_of_newer_release(recorded):
    cases = ("update-disabled", "patch-only", "release-only")
    disabled, patch, release = (_body(recorded, f"system/info/{case}.ts")["update"] for case in cases)

    assert not disabled["enabled"] and disabled["latest"] is None and disabled["latest_patch"] is None
    # a patch of the running line is also the latest release there is
    assert patch["latest"] == patch["latest_patch"] == "1.2.4"
    assert release["latest"] == "2.0.0" and release["latest_patch"] is None


async def test_a_transaction_has_long_values_and_the_storage_is_sampled(recorded):
    transaction = _body(recorded, "transactions/detail/long.ts")

    assert len(transaction["messages"][0]["summary"]) > 200
    assert len(transaction["endpoint"]) == 32  # the longest the storage takes
    assert max(map(len, transaction["tags"].values())) > 80
    assert _body(recorded, "system/settings/success.ts")["storage"]["sampling"]["rate"] not in (0, 1)


async def test_every_blob_a_recorded_transaction_refers_to_is_recorded(recorded):
    referred = {
        blob_id
        for path, content in recorded.items()
        if path.startswith("transactions/")
        for blob_id in re.findall(r'"(?:headers|body)": "([0-9a-f]{40})"', content)
    }
    served = {blob.id for blob in dataset.BLOBS.values()} | {dataset.MISSING_BLOB_ID}

    assert referred <= served and referred


def test_a_file_that_cannot_be_read_is_reported_then_repaired(tmp_path, monkeypatch):
    recorded = {"system/success.ts": "// thé\n"}
    tmp_path = tmp_path / "fixtures"
    (tmp_path / "system").mkdir(parents=True)
    # cut in the middle of a character
    (tmp_path / "system" / "success.ts").write_bytes("// thé".encode()[:-1])
    (tmp_path / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1\xff")

    monkeypatch.delenv(UPDATE, raising=False)
    differences = "\n".join(_check(recorded, tmp_path))
    assert ".DS_Store" in differences and "system/success.ts" in differences

    monkeypatch.setenv(UPDATE, "1")
    assert _check(recorded, tmp_path) == []
    assert not (tmp_path / ".DS_Store").exists()


@pytest.mark.parametrize("linked", ["system/success.ts", "system"])
def test_a_symbolic_link_is_never_written_through(tmp_path, monkeypatch, linked):
    root, outside = tmp_path / "fixtures", tmp_path / "outside"
    (outside / "system").mkdir(parents=True)
    (outside / "system" / "success.ts").write_text("not a fixture")
    (root / linked).parent.mkdir(parents=True)
    (root / linked).symlink_to(outside / linked)
    recorded = {"system/success.ts": "recorded"}

    monkeypatch.delenv(UPDATE, raising=False)
    assert f"symbolic link: {linked}" in _check(recorded, root)

    monkeypatch.setenv(UPDATE, "1")
    assert _check(recorded, root) == []
    assert (outside / "system" / "success.ts").read_text() == "not a fixture"


@pytest.mark.parametrize("value", [None, "", "0"])
def test_the_fixtures_are_written_on_demand_only(tmp_path, monkeypatch, value):
    monkeypatch.delenv(UPDATE, raising=False)
    if value is not None:
        monkeypatch.setenv(UPDATE, value)

    root = tmp_path / "fixtures"
    root.mkdir()
    assert _check({"a.ts": "recorded"}, root) == ["missing: a.ts"]
    assert list(root.iterdir()) == []


async def test_the_recording_does_not_bury_a_failure_under_logs(caplog, recorded):
    assert [record.message for record in caplog.get_records("setup")] == []
