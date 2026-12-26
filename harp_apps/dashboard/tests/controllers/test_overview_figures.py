"""The figures of the overview answers, read as a client of the API reads them."""

import json
from datetime import UTC, datetime, timedelta

import freezegun
import pytest

from harp.utils.testing.communicators import ASGICommunicator
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers.overview import OverviewController, _calculate_mean_tpdex, _format_aggregate
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin
from harp_apps.storage.utils.testing.timezones import postgresql_time_zone

NOW = datetime(2026, 12, 6, 12, 30, tzinfo=UTC)


class OverviewFiguresTestMixin(StorageTestFixtureMixin, ControllerThroughASGIFixtureMixin):
    @pytest.fixture
    def controller(self, sql_storage):
        return OverviewController(storage=sql_storage)

    async def create_scored(self, sql_storage, *scores, ago=timedelta(minutes=5), now=NOW, **kwargs):
        for score in scores:
            await self.create_transaction(sql_storage, tpdex=score, started_at=now - ago, **kwargs)

    async def get(self, client: ASGICommunicator, path, *, now=NOW):
        with freezegun.freeze_time(now):
            response = await client.http_get(path)
        assert response["status"] == 200
        return json.loads(response["body"])


class TestScoredCount(OverviewFiguresTestMixin):
    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_the_storage_counts_the_scored_transactions_of_a_bucket(self, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, 100, 0, None)

        [bucket] = await sql_storage.transactions_grouped_by_time_bucket(time_bucket="hour")

        assert (bucket["count"], bucket["tpdexCount"]) == (3, 2)


class TestMeanTpdex(OverviewFiguresTestMixin):
    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("time_range", ["1h", "24h", "7d", "1m", "1y"])
    async def test_the_mean_is_weighted_by_the_scored_transactions_of_each_bucket(
        self, client: ASGICommunicator, sql_storage: SqlStorage, time_range
    ):
        # 1h and 24h have hour buckets, the other ranges day buckets
        apart = timedelta(minutes=45) if time_range in ("1h", "24h") else timedelta(days=2)
        await self.create_scored(sql_storage, *[100] * 9)
        await self.create_scored(sql_storage, 10, None, None, ago=apart)

        body = await self.get(client, f"/api/overview?timeRange={time_range}")

        assert float(body["meanTpdex"]) == 91.0
        assert body["count"] == 12
        assert all("tpdexCount" not in bucket for bucket in body["transactions"])

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_a_bucket_scoring_zero_counts(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, 100)
        await self.create_scored(sql_storage, 0, 0, 0, ago=timedelta(hours=2))

        assert float((await self.get(client, "/api/overview"))["meanTpdex"]) == 25.0
        assert (await self.get(client, "/api/overview/summary"))["tpdex"]["mean"] == 25

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_means_are_json_numbers(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, 87, 88)

        body = await self.get(client, "/api/overview")

        assert body["meanTpdex"] == 87.5
        assert body["transactions"][-1]["meanTpdex"] == 87.5
        assert {type(bucket["meanTpdex"]) for bucket in body["transactions"]} == {float, type(None)}


def test_the_mean_is_computed_on_whole_scores():
    # 15 points over 13 transactions, then 2 scored 0: exactly 1, which summing the float means would miss
    buckets = [{"meanTpdex": 15 / 13, "tpdexCount": 13}, {"meanTpdex": 0.0, "tpdexCount": 2}]

    assert _calculate_mean_tpdex(buckets) == 1


class TestNoScore(OverviewFiguresTestMixin):
    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("time_range", ["1h", "24h", "7d", "1m", "1y"])
    async def test_a_range_without_a_transaction_has_no_score(self, client: ASGICommunicator, time_range):
        body = await self.get(client, f"/api/overview?timeRange={time_range}")

        assert body["meanTpdex"] is None
        assert {bucket["meanTpdex"] for bucket in body["transactions"]} == {None}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_an_empty_summary_has_no_score(self, client: ASGICommunicator):
        tpdex = (await self.get(client, "/api/overview/summary"))["tpdex"]

        assert tpdex["mean"] is None
        assert [point["value"] for point in tpdex["data"]] == [None] * 24

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_transactions_without_a_score_give_none(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, None, None)

        body = await self.get(client, "/api/overview")
        tpdex = (await self.get(client, "/api/overview/summary"))["tpdex"]

        assert (body["count"], body["meanTpdex"]) == (2, None)
        assert (tpdex["mean"], tpdex["data"][-1]["value"]) == (None, None)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_a_range_scoring_zero_reports_zero(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, 0, 0)

        body = await self.get(client, "/api/overview")
        tpdex = (await self.get(client, "/api/overview/summary"))["tpdex"]

        assert body["meanTpdex"] == 0 and body["meanTpdex"] is not None
        assert (tpdex["mean"], tpdex["data"][-1]["value"], tpdex["data"][0]["value"]) == (0, 0, None)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_unscored_transactions_leave_the_mean_alone(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, 80, endpoint="a")
        await self.create_scored(sql_storage, None, endpoint="a", ago=timedelta(hours=2))
        await self.create_scored(sql_storage, 40, endpoint="b")

        assert (await self.get(client, "/api/overview?endpoint=a"))["meanTpdex"] == 80
        assert (await self.get(client, "/api/overview?endpoint=b"))["meanTpdex"] == 40
        assert (await self.get(client, "/api/overview"))["meanTpdex"] == 60
        assert (await self.get(client, "/api/overview?endpoint=none"))["meanTpdex"] is None


class TestSummaryWindow(OverviewFiguresTestMixin):
    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize(
        "now, first_bucket, count",
        [
            # 23.5 hours are covered
            (datetime(2026, 12, 6, 12, 30, tzinfo=UTC), datetime(2026, 12, 5, 13, tzinfo=UTC), 47),
            # on the hour, 23: the last bucket has only just begun
            (datetime(2026, 12, 6, 12, 0, tzinfo=UTC), datetime(2026, 12, 5, 13, tzinfo=UTC), 46),
            # across midnight
            (datetime(2026, 12, 6, 0, 30, tzinfo=UTC), datetime(2026, 12, 5, 1, tzinfo=UTC), 47),
        ],
    )
    async def test_rates_cover_the_hours_from_the_first_shown_bucket(
        self, client: ASGICommunicator, sql_storage: SqlStorage, now, first_bucket, count
    ):
        in_window = [first_bucket] * (count - 1) + [now]
        for started_at in [*in_window, first_bucket - timedelta(seconds=1)]:
            await self.create_transaction(sql_storage, started_at=started_at, extras={"status_class": "5xx"})

        summary = await self.get(client, "/api/overview/summary", now=now)

        for figure in (summary["transactions"], summary["errors"]):
            assert (figure["rate"], figure["period"]) == ("2", "hour")
            assert datetime.fromisoformat(figure["data"][0]["datetime"]) == first_bucket
            assert len(figure["data"]) == 24
            assert sum(point["value"] for point in figure["data"]) == count


@pytest.mark.parametrize(
    "count, rate, period",
    [(3, "3", "day"), (47, "2", "hour"), (2820, "2", "min"), (169200, "2", "sec")],
)
def test_every_period_of_a_rate_divides_by_the_time_covered(count, rate, period):
    aggregate = _format_aggregate([], count, "count", covered=timedelta(hours=23, minutes=30))

    assert (str(aggregate["rate"]), aggregate["period"]) == (rate, period)


class TestSampledStorage(OverviewFiguresTestMixin):
    @pytest.fixture
    def controller(self, sql_storage):
        return OverviewController(storage=sql_storage, settings=StorageSettings(sampling={"rate": 0.1}))

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_the_mean_weighs_the_stored_transactions(self, client: ASGICommunicator, sql_storage: SqlStorage):
        await self.create_scored(sql_storage, 100, 100, 100)
        await self.create_scored(sql_storage, 60, ago=timedelta(hours=2))

        body = await self.get(client, "/api/overview")

        assert (body["meanTpdex"], body["count"], body["sampling"]) == (90, 4, {"rate": 0.1})


class TestDatabaseTimeZone(OverviewFiguresTestMixin):
    async def get_all(self, client, now):
        paths = [f"/api/overview?timeRange={time_range}" for time_range in ("1h", "24h", "7d", "1m", "1y")]
        return {path: await self.get(client, path, now=now) for path in [*paths, "/api/overview/summary"]}

    @parametrize_with_database_urls("postgresql")
    @pytest.mark.parametrize("zone", ["Europe/Paris", "Asia/Kolkata"])
    @pytest.mark.parametrize(
        "now",
        # the second one has the end of the daylight saving time of Europe/Paris inside its 7 days
        [NOW, datetime(2026, 10, 28, 12, 30, tzinfo=UTC)],
    )
    async def test_the_figures_are_the_same_whatever_the_time_zone_of_the_database(
        self, client: ASGICommunicator, sql_engine, sql_storage: SqlStorage, zone, now
    ):
        for ago, score in [(timedelta(minutes=5), 100), (timedelta(hours=14), 60), (timedelta(days=3, hours=12), 20)]:
            await self.create_scored(sql_storage, score, now=now, ago=ago)
        await sql_storage.record_dropped({now - timedelta(minutes=5): {"transaction": 1}})
        in_utc = await self.get_all(client, now)

        async with postgresql_time_zone(sql_engine, zone):
            answers = await self.get_all(client, now)

        assert answers == in_utc
        week = answers["/api/overview?timeRange=7d"]
        assert (week["count"], week["meanTpdex"]) == (3, 60)
        assert sum(bucket["count"] or 0 for bucket in week["transactions"]) == 3
        assert [bucket["dropped"] for bucket in week["transactions"] if bucket["partial"]] == [{"transaction": 1}]
