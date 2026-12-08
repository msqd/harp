import zoneinfo
from datetime import UTC, datetime, timedelta
from unittest.mock import ANY, Mock

import freezegun
import orjson
import pytest
from multidict import MultiDict

from harp.http import HttpRequest
from harp.utils.testing.communicators import ASGICommunicator
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers.overview import OverviewController, time_bucket_for_range
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin


class OverviewControllerTestFixtureMixin:
    @pytest.fixture
    def controller(self, sql_storage):
        return OverviewController(storage=sql_storage, handle_errors=False)


class TestOverviewSamplingRate(StorageTestFixtureMixin):
    @pytest.fixture
    def controller(self, sql_storage):
        settings = StorageSettings(sampling={"rate": 0.5, "endpoints": {"api": 0.1}})
        return OverviewController(storage=sql_storage, settings=settings, handle_errors=False)

    async def test_global_rate_is_stated_without_extrapolating_counts(self, controller, sql_storage):
        await self.create_transaction(sql_storage)
        request = Mock(spec=HttpRequest, query=MultiDict(timeRange="7d"))
        response = await controller.get_overview_data(request)
        assert response["sampling"] == {"rate": 0.5}
        assert response["count"] == 1

    async def test_endpoint_rate_is_stated_when_endpoint_is_given(self, controller):
        request = Mock(spec=HttpRequest, query=MultiDict(endpoint="api"))
        response = await controller.get_overview_data(request)
        assert response["sampling"] == {"rate": 0.1}

    async def test_unconfigured_endpoint_gets_the_global_rate(self, controller):
        request = Mock(spec=HttpRequest, query=MultiDict(endpoint="other"))
        response = await controller.get_overview_data(request)
        assert response["sampling"] == {"rate": 0.5}


class _Any24IntegerValues(object):
    "A helper object that compares equal to everything."

    def __eq__(self, other):
        return len(other) == 24 and all(lambda x: isinstance(x.get("value"), int) for x in other)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __repr__(self):
        return "<Any24Values>"


Any24IntegerValues = _Any24IntegerValues()

parametrize_with_now = pytest.mark.parametrize(
    "now",
    [
        # datetime(2023, 6, 21, 12, 10, 0),
        # datetime(2023, 6, 21, 12, 0, 0),
        datetime(2023, 6, 21, 12, 0, 0, tzinfo=zoneinfo.ZoneInfo("Australia/Sydney")),
    ],
)

parametrize_with_time_range = pytest.mark.parametrize("time_range", list(time_bucket_for_range.keys()))
parametrize_with_time_range = pytest.mark.parametrize("time_range", ["7d"])


class TestOverviewController(OverviewControllerTestFixtureMixin, StorageTestFixtureMixin):
    @parametrize_with_now
    async def test_get_summary_data_no_transactions(self, controller: OverviewController, now):
        request = Mock(spec=HttpRequest, query=MultiDict())
        with freezegun.freeze_time(now):
            response = await controller.get_summary_data(request)
        assert response == {
            "tpdex": {"data": Any24IntegerValues, "mean": 100},
            "errors": {"data": Any24IntegerValues, "period": "day", "rate": 0},
            "transactions": {"data": Any24IntegerValues, "period": "day", "rate": 0},
        }

    @parametrize_with_now
    async def test_get_summary_data_with_a_few_transactions(
        self, controller: OverviewController, sql_storage: SqlStorage, now
    ):
        with freezegun.freeze_time(now):
            await self.create_transaction(sql_storage)
            await self.create_transaction(sql_storage)
            await self.create_transaction(sql_storage)
        request = Mock(spec=HttpRequest, query=MultiDict())
        with freezegun.freeze_time(now):
            response = await controller.get_summary_data(request)
        assert response == {
            "tpdex": {"data": Any24IntegerValues, "mean": 100},
            "errors": {"data": Any24IntegerValues, "period": "day", "rate": 0},
            "transactions": {"data": Any24IntegerValues, "period": "day", "rate": 3},
        }

    @parametrize_with_now
    @parametrize_with_time_range
    async def test_get_overview_data_with_a_few_transactions(
        self, controller: OverviewController, sql_storage: SqlStorage, now, time_range
    ):
        with freezegun.freeze_time(now):
            await self.create_transaction(sql_storage)
            await self.create_transaction(sql_storage)
            await self.create_transaction(sql_storage)
        request = Mock(spec=HttpRequest, query=MultiDict(endpoint="/", timeRange=time_range))
        with freezegun.freeze_time(now):
            response = await controller.get_overview_data(request)
        assert response == {
            "count": 3,
            "errors": {"count": 0, "rate": 0.0},
            "meanDuration": 0.0,
            "meanTpdex": 100,
            "sampling": {"rate": 1},
            "timeRange": "7d",
            "transactions": ANY,
        }
        assert response["transactions"][-1]["count"] == 3


class TestOverviewPartialBuckets(OverviewControllerTestFixtureMixin, StorageTestFixtureMixin):
    NOW = datetime(2026, 12, 6, 12, 30, 0, tzinfo=UTC)

    async def overview(self, controller, time_range="24h"):
        request = Mock(spec=HttpRequest, query=MultiDict(timeRange=time_range))
        with freezegun.freeze_time(self.NOW):
            return await controller.get_overview_data(request)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_buckets_holding_drops_are_partial_with_their_counts(self, controller, sql_storage: SqlStorage):
        await sql_storage.record_dropped({self.NOW - timedelta(minutes=10): {"bodies": 3, "transactions": 1}})
        await sql_storage.record_dropped({self.NOW - timedelta(hours=5): {"messages": 2}})

        buckets = (await self.overview(controller))["transactions"]

        partial = {b["datetime"]: b for b in buckets if b["partial"]}
        assert set(partial) == {
            datetime(2026, 12, 6, 12, tzinfo=UTC),
            datetime(2026, 12, 6, 7, tzinfo=UTC),
        }
        assert partial[datetime(2026, 12, 6, 12, tzinfo=UTC)]["dropped"] == {"bodies": 3, "transactions": 1}
        assert partial[datetime(2026, 12, 6, 7, tzinfo=UTC)]["dropped"] == {"messages": 2}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_a_bucket_with_stored_transactions_and_drops_is_partial(self, controller, sql_storage: SqlStorage):
        await self.create_transaction(sql_storage, started_at=self.NOW - timedelta(minutes=5))
        await sql_storage.record_dropped({self.NOW - timedelta(minutes=2): {"transactions": 4}})

        bucket = (await self.overview(controller))["transactions"][-1]

        assert (bucket["count"], bucket["partial"], bucket["dropped"]) == (1, True, {"transactions": 4})

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_without_drops_no_bucket_is_partial(self, controller, sql_storage: SqlStorage):
        await self.create_transaction(sql_storage, started_at=self.NOW - timedelta(minutes=5))

        response = await self.overview(controller)

        assert all(b["partial"] is False and "dropped" not in b for b in response["transactions"])
        assert response["count"] == 1

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_drops_older_than_the_range_are_left_out(self, controller, sql_storage: SqlStorage):
        await sql_storage.record_dropped({self.NOW - timedelta(days=3): {"bodies": 3}})

        assert not any(b["partial"] for b in (await self.overview(controller))["transactions"])

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_the_endpoint_filter_leaves_the_flag_global(self, controller, sql_storage: SqlStorage):
        await self.create_transaction(sql_storage, endpoint="a", started_at=self.NOW - timedelta(hours=3))
        await sql_storage.record_dropped({self.NOW - timedelta(minutes=10): {"bodies": 3}})
        request = Mock(spec=HttpRequest, query=MultiDict(endpoint="a", timeRange="24h"))

        with freezegun.freeze_time(self.NOW):
            response = await controller.get_overview_data(request)

        assert [b["dropped"] for b in response["transactions"] if b["partial"]] == [{"bodies": 3}]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_the_flag_survives_a_restart(self, controller, sql_storage: SqlStorage):
        await sql_storage.record_dropped({self.NOW - timedelta(minutes=10): {"bodies": 3}})
        before = await self.overview(controller)

        after = await self.overview(OverviewController(storage=sql_storage, handle_errors=False))

        assert after["transactions"] == before["transactions"]
        assert sum(b["partial"] for b in after["transactions"]) == 1

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_daily_buckets_flag_the_day(self, controller, sql_storage: SqlStorage):
        await sql_storage.record_dropped({self.NOW - timedelta(days=2, hours=1): {"bodies": 3}})

        buckets = (await self.overview(controller, "7d"))["transactions"]

        assert [b["datetime"] for b in buckets if b["partial"]] == [datetime(2026, 12, 4, tzinfo=UTC)]


class TestOverviewControllerThroughASGI(
    OverviewControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @parametrize_with_now
    async def test_get_summary_data_with_a_few_transactions_using_asgi(
        self, client: ASGICommunicator, sql_storage: SqlStorage, now
    ):
        with freezegun.freeze_time(now):
            await self.create_transaction(sql_storage)
            await self.create_transaction(sql_storage)
            await self.create_transaction(sql_storage)

            response = await client.http_get("/api/overview/summary")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)

        assert orjson.loads(response["body"]) == {
            "tpdex": {"data": Any24IntegerValues, "mean": 100},
            "errors": {"data": Any24IntegerValues, "period": "day", "rate": "0"},
            "transactions": {"data": Any24IntegerValues, "period": "day", "rate": "3"},
        }


class TestOverviewControllerNulByteThroughASGI(
    OverviewControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_endpoint_with_nul_byte(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_transaction(sql_storage, endpoint="ab")

        response = await client.http_get("/api/overview/?endpoint=a%00b")

        assert response["status"] == 200
        assert orjson.loads(response["body"])["errors"]["count"] == 0
        assert all(not bucket["count"] for bucket in orjson.loads(response["body"])["transactions"])
