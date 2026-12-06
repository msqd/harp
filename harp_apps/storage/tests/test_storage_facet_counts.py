from datetime import UTC, datetime, timedelta

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin

T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)


class TestFacetCounts(StorageTestFixtureMixin):
    async def at(self, sql_storage: SqlStorage, minutes: int = 0, *, method="GET", status="2xx", **kwargs):
        kwargs.setdefault("extras", {"method": method, "status_class": status})
        return await self.create_transaction(sql_storage, started_at=T0 + timedelta(minutes=minutes), **kwargs)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_every_facet(self, sql_storage: SqlStorage):
        starred = await self.at(sql_storage, endpoint="a", method="GET", status="2xx")
        await self.at(sql_storage, endpoint="a", method="POST", status="5xx")
        await self.at(sql_storage, endpoint="b", method="GET", status="2xx")
        await sql_storage.set_user_flag(transaction_id=starred.id, username="anonymous", flag=1)

        counts = await sql_storage.get_facet_counts(username="anonymous")

        assert counts == {
            "endpoint": {"a": 2, "b": 1},
            "method": {"GET": 2, "POST": 1},
            "status": {"2xx": 2, "5xx": 1},
            "flag": {"favorite": 1, "NULL": 2},
        }

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_follow_the_search(self, sql_storage: SqlStorage):
        await self.at(sql_storage, endpoint="needle", method="GET")
        await self.at(sql_storage, endpoint="hay", method="POST")

        counts = await sql_storage.get_facet_counts(username="anonymous", text_search="needle")

        assert counts["endpoint"] == {"needle": 1, "hay": 0}
        assert counts["method"] == {"GET": 1}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_follow_the_period_and_outside_values_count_zero(self, sql_storage: SqlStorage):
        await self.at(sql_storage, -5, endpoint="old", method="DELETE")
        await self.at(sql_storage, 5, endpoint="new", method="GET")
        await self.at(sql_storage, 10, endpoint="new", method="GET")

        counts = await sql_storage.get_facet_counts(username="anonymous", from_=T0, to=T0 + timedelta(minutes=10))

        assert counts["endpoint"] == {"old": 0, "new": 1}
        assert counts["method"] == {"GET": 1}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_empty_endpoint_is_zero_filled(self, sql_storage: SqlStorage):
        await self.at(sql_storage, -5, endpoint="")
        await self.at(sql_storage, 5, endpoint="new")

        counts = await sql_storage.get_facet_counts(username="anonymous", from_=T0, to=T0 + timedelta(minutes=10))

        assert counts["endpoint"] == {"": 0, "new": 1}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_flags_are_the_users_own(self, sql_storage: SqlStorage):
        await sql_storage.create_users(["alice"])
        transaction = await self.at(sql_storage)
        await sql_storage.set_user_flag(transaction_id=transaction.id, username="alice", flag=1)

        alice = await sql_storage.get_facet_counts(username="alice")
        anonymous = await sql_storage.get_facet_counts(username="anonymous")

        assert alice["flag"] == {"favorite": 1}
        assert anonymous["flag"] == {"NULL": 1}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_empty_storage(self, sql_storage: SqlStorage):
        assert await sql_storage.get_facet_counts(username="anonymous") == {
            "endpoint": {},
            "method": {},
            "status": {},
            "flag": {},
        }
