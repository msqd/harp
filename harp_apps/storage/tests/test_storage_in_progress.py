from datetime import UTC, datetime, timedelta, timezone

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.constants import ABANDONED, IN_PROGRESS_MAX_AGE
from harp_apps.storage.models import Transaction as SqlTransaction
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin

NOW = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)


def ids(result):
    return [t.id for t in result]


class TestInProgressTransactions(StorageTestFixtureMixin):
    async def started(self, sql_storage: SqlStorage, age: timedelta, *, finished: bool = False, **kwargs):
        started_at = NOW - age
        # explicit ids following the start time (then creation order): generated ones may order randomly within a ms
        self.created = getattr(self, "created", 0) + 1
        return await self.create_transaction(
            sql_storage,
            id=f"{started_at:%Y%m%d%H%M%S}-{self.created:03d}",
            started_at=started_at,
            finished_at=started_at + timedelta(seconds=1) if finished else None,
            **kwargs,
        )

    def test_threshold_is_five_minutes(self):
        assert IN_PROGRESS_MAX_AGE == timedelta(minutes=5)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_recent_unfinished_is_counted_not_listed(self, sql_storage: SqlStorage):
        finished = await self.started(sql_storage, timedelta(seconds=30), finished=True)
        await self.started(sql_storage, timedelta(seconds=30))

        result = await sql_storage.get_transaction_list(username="anonymous", now=NOW)

        assert ids(result) == [finished.id]
        assert result.meta["total"] == 1
        assert result.meta["in_progress"] == 1

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_transaction_moves_to_items_once_finished(self, sql_storage: SqlStorage):
        pending = await self.started(sql_storage, timedelta(seconds=30))
        before = await sql_storage.get_transaction_list(username="anonymous", now=NOW)

        async with sql_storage.begin() as session:
            await session.execute(
                SqlTransaction.__table__.update()
                .where(SqlTransaction.id == pending.id)
                .values(finished_at=NOW - timedelta(seconds=10))
            )
        after = await sql_storage.get_transaction_list(username="anonymous", now=NOW)

        assert (ids(before), before.meta["in_progress"]) == ([], 1)
        assert (ids(after), after.meta["in_progress"]) == ([pending.id], 0)
        assert ABANDONED not in after.items[0].markers

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_old_unfinished_is_listed_as_abandoned_and_not_counted(self, sql_storage: SqlStorage):
        abandoned = await self.started(sql_storage, IN_PROGRESS_MAX_AGE + timedelta(seconds=1))
        finished = await self.started(sql_storage, timedelta(minutes=30), finished=True)

        result = await sql_storage.get_transaction_list(username="anonymous", now=NOW)

        assert set(ids(result)) == {abandoned.id, finished.id}
        assert result.meta["in_progress"] == 0
        by_id = {t.id: t for t in result}
        assert ABANDONED in by_id[abandoned.id].markers
        assert ABANDONED not in by_id[finished.id].markers

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_threshold_boundary_is_abandoned(self, sql_storage: SqlStorage):
        edge = await self.started(sql_storage, IN_PROGRESS_MAX_AGE)

        result = await sql_storage.get_transaction_list(username="anonymous", now=NOW)

        assert ids(result) == [edge.id]
        assert result.meta["in_progress"] == 0

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_in_progress_follows_filters_search_and_period(self, sql_storage: SqlStorage):
        await self.started(sql_storage, timedelta(seconds=30), endpoint="needle")
        await self.started(sql_storage, timedelta(seconds=30), endpoint="hay")
        await self.started(sql_storage, timedelta(seconds=20), endpoint="needle")

        everything = await sql_storage.get_transaction_list(username="anonymous", now=NOW)
        by_search = await sql_storage.get_transaction_list(username="anonymous", now=NOW, text_search="needle")
        by_endpoint = await sql_storage.get_transaction_list(
            username="anonymous", now=NOW, filters={"endpoint": ["hay"]}
        )
        by_period = await sql_storage.get_transaction_list(
            username="anonymous", now=NOW, from_=NOW - timedelta(seconds=25)
        )

        assert everything.meta["in_progress"] == 3
        assert by_search.meta["in_progress"] == 2
        assert by_endpoint.meta["in_progress"] == 1
        assert by_period.meta["in_progress"] == 1

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_facet_counts_leave_out_in_progress(self, sql_storage: SqlStorage):
        await self.started(
            sql_storage,
            timedelta(minutes=1),
            finished=True,
            endpoint="a",
            extras={"method": "GET", "status_class": "2xx"},
        )
        await self.started(sql_storage, timedelta(minutes=1), endpoint="a", extras={"method": "POST"})
        await self.started(sql_storage, timedelta(minutes=10), endpoint="a", extras={"method": "PUT"})

        counts = await sql_storage.get_facet_counts(username="anonymous", now=NOW)

        assert counts["endpoint"] == {"a": 2}
        assert counts["method"] == {"GET": 1, "PUT": 1}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_aware_now_in_another_timezone_is_converted(self, sql_storage: SqlStorage):
        await self.started(sql_storage, timedelta(seconds=30))

        result = await sql_storage.get_transaction_list(
            username="anonymous", now=NOW.astimezone(timezone(timedelta(hours=2)))
        )

        assert (ids(result), result.meta["in_progress"]) == ([], 1)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_detail_marks_old_unfinished_as_abandoned_only(self, sql_storage: SqlStorage):
        abandoned = await self.started(sql_storage, IN_PROGRESS_MAX_AGE)
        running = await self.started(sql_storage, timedelta(seconds=30))
        done = await self.started(sql_storage, timedelta(minutes=30), finished=True)

        got = {
            t.id: await sql_storage.get_transaction(t.id, username="anonymous", now=NOW)
            for t in (abandoned, running, done)
        }

        assert ABANDONED in got[abandoned.id].markers
        assert ABANDONED not in got[running.id].markers
        assert ABANDONED not in got[done.id].markers

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_in_progress_ignores_the_cursor(self, sql_storage: SqlStorage):
        done = await self.started(sql_storage, timedelta(minutes=2), finished=True)
        await self.started(sql_storage, timedelta(seconds=30))
        newer_done = await self.started(sql_storage, timedelta(seconds=20), finished=True)

        result = await sql_storage.get_transaction_list(username="anonymous", now=NOW, cursor=done.id)

        assert ids(result) == [done.id]
        assert result.meta["total"] == 1
        assert result.meta["in_progress"] == 1
        assert newer_done.id not in ids(result)
