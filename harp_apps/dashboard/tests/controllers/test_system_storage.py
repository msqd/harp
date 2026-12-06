from datetime import UTC, datetime, timedelta

import orjson
from sqlalchemy import select

from harp.typedefs import GlobalSettings
from harp_apps.janitor.settings import JanitorSettings

from harp.utils.testing.databases import parametrize_with_blob_storages_urls, parametrize_with_database_urls
from harp.views.json import serialize
from harp_apps.dashboard.controllers.system import SystemController
from harp_apps.dashboard.tests._mixins import SystemControllerTestFixtureMixin, parametrize_with_settings
from harp_apps.storage.models import Metric, MetricValue
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin

SAMPLED_AT = datetime(2026, 12, 1, 10, 30, tzinfo=UTC)
EMPTY = {}


class TestSystemControllerStorageCounts(
    SystemControllerTestFixtureMixin,
    StorageTestFixtureMixin,
):
    async def _insert_sample(self, sql_storage, values, created_at):
        async with sql_storage.session_factory() as session:
            for name, value in values.items():
                metric = (await session.execute(select(Metric).where(Metric.name == name))).scalar_one_or_none()
                if metric is None:
                    metric = Metric(name=name)
                    session.add(metric)
                    await session.flush()
                session.add(MetricValue(metric_id=metric.id, value=value, created_at=created_at))
            await session.commit()

    async def _get_storage(self, controller):
        return orjson.loads(serialize(await controller.get_storage()))

    @parametrize_with_settings(EMPTY)
    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_returns_sample_time_and_period(self, controller: SystemController, sql_storage):
        controller.settings = GlobalSettings({"janitor": JanitorSettings(period=42)})
        await self._insert_sample(sql_storage, {"storage.transactions": 0, "storage.messages": 0}, SAMPLED_AT)

        payload = await self._get_storage(controller)

        assert payload["counts"] == {"transactions": 0, "messages": 0}
        assert payload["sampled_at"] == {
            "transactions": "2026-12-01T10:30:00+00:00",
            "messages": "2026-12-01T10:30:00+00:00",
        }
        assert payload["period"] == 42

    @parametrize_with_settings(EMPTY)
    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_returns_newest_sample_time(self, controller: SystemController, sql_storage):
        await self._insert_sample(sql_storage, {"storage.transactions": 0}, SAMPLED_AT)
        await self._insert_sample(sql_storage, {"storage.transactions": 7}, SAMPLED_AT + timedelta(seconds=42))

        payload = await self._get_storage(controller)

        assert payload["counts"] == {"transactions": 7}
        assert payload["sampled_at"] == {"transactions": "2026-12-01T10:30:42+00:00"}

    @parametrize_with_settings(EMPTY)
    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_runs_no_count_query(self, controller: SystemController, sql_storage):
        await self._insert_sample(sql_storage, {"storage.transactions": 3}, SAMPLED_AT)
        sql_storage.install_debugging_instrumentation()

        await controller.get_storage()

        queries = " ".join(sql_storage.sql_queries).lower()
        assert "metric_values" in queries
        assert "count(" not in queries
        assert "from transactions" not in queries
        assert "from messages" not in queries
        assert "from blobs" not in queries

    @parametrize_with_settings(EMPTY)
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_period_is_null_without_janitor(self, controller: SystemController):
        assert (await self._get_storage(controller))["period"] is None

    @parametrize_with_settings(EMPTY)
    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_dropped_metrics_are_not_sampled_counts(self, controller: SystemController, sql_storage):
        await self._insert_sample(sql_storage, {"storage.transactions": 1, "storage.dropped.foo": 5}, SAMPLED_AT)

        payload = await self._get_storage(controller)

        assert set(payload["counts"]) == {"transactions"}
        assert set(payload["sampled_at"]) == {"transactions"}
