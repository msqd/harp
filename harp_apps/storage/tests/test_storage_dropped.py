from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.models import MetricValue
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.types import DroppedAlreadyRecorded

T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)
HOUR_BEFORE = T0 - timedelta(hours=1)


async def count_values(sql_storage: SqlStorage) -> int:
    async with sql_storage.session_factory() as session:
        return (await session.execute(select(func.count()).select_from(MetricValue))).scalar_one()


class TestDropped:
    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_are_stored_as_storage_dropped_metrics(self, sql_storage: SqlStorage):
        await sql_storage.record_dropped({T0: {"bodies": 3, "transactions": 1}})

        assert await count_values(sql_storage) == 2
        assert (await sql_storage.metrics.find_one({"name": "storage.dropped.bodies"})).name == "storage.dropped.bodies"
        assert await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=HOUR_BEFORE) == {
            T0: {"bodies": 3, "transactions": 1}
        }

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_are_summed_per_bucket(self, sql_storage: SqlStorage):
        await sql_storage.record_dropped({T0 + timedelta(minutes=1): {"bodies": 3}})
        await sql_storage.record_dropped({T0 + timedelta(minutes=30): {"bodies": 2, "messages": 1}})
        await sql_storage.record_dropped({T0 + timedelta(hours=1): {"bodies": 5}})

        result = await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=HOUR_BEFORE)

        assert result == {T0: {"bodies": 5, "messages": 1}, T0 + timedelta(hours=1): {"bodies": 5}}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_drops_before_the_start_are_left_out(self, sql_storage: SqlStorage):
        await sql_storage.record_dropped({T0 - timedelta(days=2): {"bodies": 3}})

        assert await sql_storage.dropped_by_time_bucket(time_bucket="day", start_datetime=T0 - timedelta(days=1)) == {}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_other_metrics_are_not_drops(self, sql_storage: SqlStorage):
        await sql_storage.metrics.insert_values({"storage.transactions": 12}, at=T0)

        assert await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=HOUR_BEFORE) == {}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_nothing_is_written_without_counts(self, sql_storage: SqlStorage):
        await sql_storage.record_dropped({})

        assert await count_values(sql_storage) == 0

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_a_batch_is_written_whole_or_not_at_all(self, sql_storage: SqlStorage):
        # a stale row makes the second value of the batch fail
        await sql_storage.metrics.insert_values({"storage.dropped.messages": 9}, at=T0)
        batch = {T0: {"bodies": 1, "messages": 1}}

        with pytest.raises(DroppedAlreadyRecorded):
            await sql_storage.record_dropped(batch)

        assert await count_values(sql_storage) == 1  # the stale row alone

        async with sql_storage.session_factory() as session:
            await session.execute(delete(MetricValue))
            await session.commit()
        await sql_storage.record_dropped(batch)

        assert await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=HOUR_BEFORE) == {
            T0: {"bodies": 1, "messages": 1}
        }

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_a_metric_created_by_another_writer_in_between_is_reused(self, sql_storage: SqlStorage):
        real_create = sql_storage.metrics.create

        async def create_after_a_rival(values, /, *, session):
            await real_create(values, session=session)  # the rival commits the metric first
            return await real_create(values, session=session)

        sql_storage.metrics.create = create_after_a_rival

        await sql_storage.record_dropped({T0: {"bodies": 3}})

        assert await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=T0 - timedelta(hours=1)) == {
            T0: {"bodies": 3}
        }
