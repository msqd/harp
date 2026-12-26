"""
The JSON of every dashboard API route, byte for byte, over data exercising each optional field: the contract clients are
written against. A change in these snapshots is a change of the API.
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from harp.controllers import ProxyControllerResolver
from harp.utils.testing.databases import parametrize_with_blob_storages_urls, parametrize_with_database_urls
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers import DashboardController, overview, system
from harp_apps.dashboard.controllers.blobs import BlobsController
from harp_apps.dashboard.controllers.overview import OverviewController
from harp_apps.dashboard.controllers.system import SystemController
from harp_apps.dashboard.controllers.transactions import TransactionsController
from harp_apps.dashboard.settings import DashboardSettings
from harp_apps.dashboard.utils import dates
from harp_apps.janitor.settings import JanitorSettings
from harp_apps.proxy.settings import EndpointSettings
from harp_apps.proxy.settings.endpoint import Endpoint
from harp_apps.storage.models import Metric, MetricValue
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin
from harp_apps.update_check import service as update_check_service
from harp_apps.update_check.service import UpdateCheck
from harp_apps.update_check.settings import UpdateCheckSettings

NOW = datetime(2026, 10, 1, 12, 30, tzinfo=UTC)

ENDPOINTS = [
    {
        "name": "api",
        "port": 4000,
        "description": "Café ☕ & <crème>",
        "remote": {
            "min_pool_size": 1,
            "break_on": ["http_5xx"],
            "check_after": 3600,
            "endpoints": [
                {"url": "http://user:hunter2@one.example/"},  # pragma: allowlist secret
                {"url": "http://two.example/", "pools": ["fallback"]},
                {
                    "url": "http://three.example/",
                    "liveness": {"type": "leaky", "rate": 2, "capacity": 30, "threshold": 1},
                },
            ],
            "probe": {"path": "/health", "headers": {"x-api-key": "s3cret"}, "timeout": 5},  # pragma: allowlist secret
            "liveness": {"type": "inherit"},
        },
    },
    {
        "name": "naive",
        "remote": {
            "break_on": ["network_error"],
            "endpoints": [
                {"url": "http://four.example/", "liveness": {"type": "naive", "failure_threshold": 3}},
                {"url": "http://five.example/", "liveness": {"type": "ignore"}},
            ],
        },
    },
    {"name": "custom", "port": 4002, "controller": "harp.controllers.RoutingController"},
]


class _FrozenDatetime(datetime):
    """``now()`` answers a plain datetime, which the serializer writes as in production."""

    @classmethod
    def now(cls, tz=None):
        return NOW


@pytest.fixture(autouse=True)
def stable_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(dates, "datetime", _FrozenDatetime)
    monkeypatch.setattr(overview, "datetime", _FrozenDatetime)
    monkeypatch.setattr(system, "__version__", "1.2.3")
    monkeypatch.setattr(system, "__revision__", "abcdef0")
    monkeypatch.setattr(update_check_service, "__version__", "1.2.3")

    async def get_python_dependencies():
        return ["zeta==1.0", "alpha==2.0", "-e git+https://example.com/repo#egg=édition", "bare"]

    monkeypatch.setattr(system, "get_python_dependencies", get_python_dependencies)
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(DashboardController, "static_build_path", str(tmp_path))


def make_controller(sql_storage, blob_storage, *, global_settings, update_check=None, storage_settings=None):
    resolver = ProxyControllerResolver()
    for values in ENDPOINTS:
        endpoint = Endpoint(settings=EndpointSettings(**values))
        resolver.add_endpoint(endpoint, controller=object())
    if "api" in resolver.endpoints:
        remote = resolver.endpoints["api"].remote
        remote["http://three.example/"].failure("CONNECT_ERROR")
        remote.refresh()
        remote.set_up("http://two.example/")

    return DashboardController(
        sql_storage,
        DashboardSettings(auth={"type": "none"}, devserver={"enabled": False}),
        AsyncClient(),
        blobs=BlobsController(storage=blob_storage),
        overview=OverviewController(storage=sql_storage, settings=storage_settings),
        system=SystemController(
            storage=sql_storage, settings=global_settings, resolver=resolver, update_check=update_check
        ),
        transactions=TransactionsController(storage=sql_storage),
    )


class RecordedResponsesMixin(StorageTestFixtureMixin, ControllerThroughASGIFixtureMixin):
    async def answer(self, client, method, path, body=b""):
        headers = [(b"content-type", b"application/json")] if method != "GET" else None
        response = await client.http_request(method, path, headers=headers, body=body)
        sent = {name.lower(): value for name, value in response["headers"]}
        # rendered by the dashboard itself, not by the views of the server: blobs carry their own headers on top
        assert sent[b"x-frame-options"] == b"DENY", (method, path)
        content_type = sent[b"content-type"]
        return f"{response['status']} {content_type.decode()} {response['body'].decode()}"


class TestRecordedResponses(RecordedResponsesMixin):
    """Data exercising every optional field."""

    @pytest.fixture
    def controller(self, sql_storage, blob_storage):
        update_check = UpdateCheck(UpdateCheckSettings(), current="1.2.3", environ={})
        update_check.latest = "2.0.0"
        update_check.latest_patch = "1.2.4"
        update_check.checked_at = NOW
        return make_controller(
            sql_storage,
            blob_storage,
            global_settings={
                "storage": StorageSettings(url="sqlite+aiosqlite:///harp.db"),
                "janitor": JanitorSettings(period=42),
                "custom": {
                    "password": "hunter2",  # pragma: allowlist secret
                    "label": "naïve – ☃",
                    "ratio": float("inf"),
                    "none": None,
                    "items": [1, 1.0, True],
                },
            },
            update_check=update_check,
            storage_settings=StorageSettings(sampling={"rate": 0.5, "endpoints": {"api": 0.1}}),
        )

    async def seed(self, sql_storage, blob_storage):
        async def transaction(id, started_at, *, tags=None, messages=(), **values):
            created = await self.create_transaction(sql_storage, id=id, started_at=started_at, **values)
            if tags:
                await sql_storage.transactions.set_tags(created, tags)
            for message in messages:
                await self.create_message(sql_storage, transaction_id=id, **message)

        hour = timedelta(hours=1)
        await transaction(
            "tx-full",
            NOW - hour,
            endpoint="api",
            finished_at=NOW - hour + timedelta(seconds=1.5),
            elapsed=0.1 + 0.2,
            ttfb=12.0,
            tpdex=87,
            markers={"rerun"},
            extras={"method": "GET", "status_class": "2xx", "remote": "http://one.example/", "cached": True},
            tags={"env": "préprod", "team": "a"},
            messages=(
                {
                    "id": 1,
                    "kind": "request",
                    "summary": "GET /café?q=☃ HTTP/1.1",
                    "headers": "a" * 40,
                    "body": "b" * 40,
                    "created_at": NOW - hour,
                },
                {
                    "id": 2,
                    "kind": "response",
                    "summary": "HTTP/1.1 200 OK",
                    "headers": "c" * 40,
                    "body": "d" * 40,
                    "created_at": NOW - hour + timedelta(seconds=1.25, microseconds=7),
                },
            ),
        )
        await transaction(
            "tx-error",
            NOW - 3 * hour,
            endpoint=None,
            extras={"method": "POST", "status_class": "ERR", "no_cache": True},
            messages=(
                {
                    "id": 3,
                    "kind": "error",
                    "summary": "ConnectError",
                    "headers": None,
                    "body": None,
                    "created_at": NOW - 3 * hour,
                },
            ),
        )
        await transaction(
            "tx-second",
            NOW - 3 * hour + timedelta(minutes=1),
            endpoint="naive",
            elapsed=2.0,
            tpdex=42,
            extras={"method": "PUT", "status_class": "5xx"},
        )
        await transaction("tx-old", NOW - timedelta(days=3), endpoint="api", elapsed=4.0, tpdex=100)
        await transaction("tx-abandoned", datetime(2000, 1, 1, tzinfo=UTC), endpoint="api", finished_at=None)
        await transaction("tx-running", datetime(2100, 1, 1, tzinfo=UTC), endpoint="api", finished_at=None)
        await sql_storage.set_user_flag(transaction_id="tx-full", username="anonymous", flag=1)

        await sql_storage.record_dropped(
            {NOW - timedelta(hours=1): {"transactions": 3, "messages": 6}, NOW - timedelta(hours=2): {"blobs": 1}}
        )
        async with sql_storage.session_factory() as session:
            metrics = {name: Metric(name=name) for name in ("storage.transactions", "storage.messages")}
            session.add_all(metrics.values())
            await session.flush()
            session.add(MetricValue(metric_id=metrics["storage.transactions"].id, value=6, created_at=NOW))
            session.add(MetricValue(metric_id=metrics["storage.messages"].id, value=None, created_at=NOW))
            await session.commit()

        return await self.create_blob(blob_storage, b'{"caf\xc3\xa9": 1}', content_type="application/json")

    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_every_route(self, controller, client, sql_storage, blob_storage, snapshot):
        blob = await self.seed(sql_storage, blob_storage)

        requests = [
            ("GET", "/api/system/"),
            ("GET", "/api/system/proxy"),
            ("GET", "/api/system/settings"),
            ("GET", "/api/system/dependencies"),
            ("GET", "/api/system/storage"),
            ("GET", "/api/overview/"),
            ("GET", "/api/overview/?timeRange=7d&endpoint=api"),
            ("GET", "/api/overview/summary"),
            ("GET", "/api/transactions/filters"),
            (
                "GET",
                "/api/transactions/filters?endpoint=api&method=GET&status=2xx&flag=favorite&tpdexmin=1&tag=team:a",
            ),
            ("GET", "/api/transactions/"),
            ("GET", "/api/transactions/?page=2"),
            ("GET", "/api/transactions/tx-full"),
            ("GET", "/api/transactions/tx-error"),
            ("GET", "/api/transactions/tx-abandoned"),
            ("GET", "/api/transactions/tx-running"),
            ("GET", f"/api/blobs/{blob.id}"),
            ("PUT", "/api/transactions/tx-old/flags/favorite"),
            ("DELETE", "/api/transactions/tx-old/flags/favorite"),
            ("GET", "/api/transactions/missing"),
            ("GET", "/api/transactions/?page=nope"),
            ("GET", "/api/unknown"),
        ]
        answers = {f"{method} {path}": await self.answer(client, method, path) for method, path in requests}
        for index, action in enumerate(("down", "checking", "up")):
            body = f'{{"endpoint": "api", "action": "{action}", "index": {index}}}'.encode()
            answers[f"PUT /api/system/proxy {action}"] = await self.answer(client, "PUT", "/api/system/proxy", body)

        # every route of the router is recorded
        for route in controller.router.routes():
            path = re.compile(re.sub(r"\{[^}]+\}", "[^/?]+", route.path) + r"/?($|\?| )")
            for method in route.methods:
                assert any(key.startswith(method + " ") and path.match(key.split(" ", 1)[1]) for key in answers), (
                    method,
                    route.path,
                )

        assert answers == snapshot


class TestRecordedResponsesOfAnEmptyInstance(RecordedResponsesMixin):
    """Empty database, no janitor, no update check, no storage settings, no endpoint."""

    @pytest.fixture
    def controller(self, sql_storage, blob_storage, monkeypatch):
        monkeypatch.setitem(globals(), "ENDPOINTS", [])
        return make_controller(sql_storage, blob_storage, global_settings={})

    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_every_route(self, client, snapshot):
        paths = (
            "/api/system/",
            "/api/system/proxy",
            "/api/system/settings",
            "/api/system/storage",
            "/api/overview/",
            "/api/overview/summary",
            "/api/transactions/filters",
            "/api/transactions/",
        )

        assert {path: await self.answer(client, "GET", path) for path in paths} == snapshot


INF = float("inf")
NAN = float("nan")

#: Every float setting the proxy route shows, at the values a configuration accepts and JSON cannot write.
NOT_FINITE_ENDPOINTS = [
    {
        "name": name,
        "remote": {
            "break_on": ["network_error"],
            "check_after": value,
            "probe": {"interval": value, "timeout": value},
            "endpoints": [
                {
                    "url": "http://one.example/",
                    "liveness": {"type": "leaky", "rate": value, "capacity": value, "threshold": value},
                }
            ],
        },
    }
    for name, value in (("inf", INF), ("negative-inf", -INF), ("nan", NAN))
]


class TestRecordedResponsesOfNotFiniteSettings(RecordedResponsesMixin):
    @pytest.fixture
    def controller(self, sql_storage, blob_storage, monkeypatch):
        monkeypatch.setitem(globals(), "ENDPOINTS", NOT_FINITE_ENDPOINTS)
        return make_controller(sql_storage, blob_storage, global_settings={})

    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_the_proxy_route(self, controller, client, snapshot):
        answers = {"GET": await self.answer(client, "GET", "/api/system/proxy")}
        for action in ("down", "up"):
            body = f'{{"endpoint": "inf", "action": "{action}", "index": 0}}'.encode()
            answers[f"PUT {action}"] = await self.answer(client, "PUT", "/api/system/proxy", body)

        assert answers == snapshot
