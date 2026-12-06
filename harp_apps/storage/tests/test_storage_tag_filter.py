from datetime import UTC, datetime, timedelta

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin

T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)


class TestStorageTagFilter(StorageTestFixtureMixin):
    async def tagged(self, sql_storage: SqlStorage, id: str, **tags):
        transaction = await self.create_transaction(sql_storage, id=id)
        if tags:
            await sql_storage.transactions.set_tags(transaction, tags)
        return transaction

    async def ids(self, sql_storage: SqlStorage, tag, **kwargs):
        result = await sql_storage.get_transaction_list(username="anonymous", filters={"tag": tag}, **kwargs)
        assert result.meta["total"] == len(result)
        return sorted(item.id for item in result)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_all_keys_must_match(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme", env="prod")
        await self.tagged(sql_storage, "b", client="acme", env="dev")
        await self.tagged(sql_storage, "c", client="other", env="prod")

        assert await self.ids(sql_storage, {"client": ["acme"], "env": ["prod"]}) == ["a"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_values_of_one_key_match_any(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme")
        await self.tagged(sql_storage, "b", client="globex")
        await self.tagged(sql_storage, "c", client="other")
        await self.tagged(sql_storage, "d")

        assert await self.ids(sql_storage, {"client": ["acme", "globex"]}) == ["a", "b"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_unknown_key_or_value_matches_nothing(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme")

        assert await self.ids(sql_storage, {"unknown": ["x"]}) == []
        assert await self.ids(sql_storage, {"client": ["x"]}) == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_value_is_not_matched_under_another_key(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme")
        await self.tagged(sql_storage, "b", env="acme")

        assert await self.ids(sql_storage, {"env": ["acme"]}) == ["b"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_matching_transaction_is_one_row(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme", env="prod")

        assert await self.ids(sql_storage, {"client": ["acme", "acme"], "env": ["prod"]}) == ["a"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_matching_transaction_keeps_all_its_tags(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme", env="prod")

        result = await sql_storage.get_transaction_list(username="anonymous", filters={"tag": {"client": ["acme"]}})

        assert result[0].tags == {"client": "acme", "env": "prod"}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_combines_with_search(self, sql_storage: SqlStorage):
        first = await self.create_transaction(sql_storage, id="a", endpoint="needle")
        second = await self.create_transaction(sql_storage, id="b", endpoint="hay")
        for transaction in (first, second):
            await sql_storage.transactions.set_tags(transaction, {"client": "acme"})

        assert await self.ids(sql_storage, {"client": ["acme"]}, text_search="needle") == ["a"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_nul_byte_matches_nothing_and_is_never_stripped(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme")

        assert await self.ids(sql_storage, {"client": ["ac\x00me"]}) == []
        assert await self.ids(sql_storage, {"cl\x00ient": ["acme"]}) == []
        # a NUL value among others only drops that value
        assert await self.ids(sql_storage, {"client": ["ac\x00me", "acme"]}) == ["a"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_sql_metacharacters_are_data(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, "a", client="acme")

        assert await self.ids(sql_storage, {"client": ["acme' OR '1'='1", "%"]}) == []


class TestTagFacetCounts(StorageTestFixtureMixin):
    async def tagged(self, sql_storage: SqlStorage, minutes: int = 0, /, tags=None, **kwargs):
        transaction = await self.create_transaction(sql_storage, started_at=T0 + timedelta(minutes=minutes), **kwargs)
        if tags:
            await sql_storage.transactions.set_tags(transaction, tags)
        return transaction

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_per_key_highest_first(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, tags={"client": "acme", "env": "prod"})
        await self.tagged(sql_storage, tags={"client": "globex", "env": "prod"})
        await self.tagged(sql_storage, tags={"client": "globex"})
        await self.tagged(sql_storage)

        counts = await sql_storage.get_facet_counts(username="anonymous")

        assert counts["tags"] == {"client": {"globex": 2, "acme": 1}, "env": {"prod": 2}}
        assert list(counts["tags"]["client"]) == ["globex", "acme"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_ties_are_ordered_by_value(self, sql_storage: SqlStorage):
        for value in ("b", "c", "a"):
            await self.tagged(sql_storage, tags={"client": value})

        counts = await sql_storage.get_facet_counts(username="anonymous")

        assert list(counts["tags"]["client"]) == ["a", "b", "c"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_a_key_keeps_its_top_20_values(self, sql_storage: SqlStorage):
        for index in range(22):
            for _ in range(index + 1):
                await self.tagged(sql_storage, tags={"client": f"v{index:02}", "env": "x"})

        counts = await sql_storage.get_facet_counts(username="anonymous")

        assert list(counts["tags"]["client"]) == [f"v{index:02}" for index in range(21, 1, -1)]
        assert counts["tags"]["client"]["v21"] == 22
        assert counts["tags"]["env"] == {"x": sum(range(1, 23))}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_follow_search_period_and_progress_like_the_list(self, sql_storage: SqlStorage):
        await self.tagged(sql_storage, 5, tags={"client": "acme"}, endpoint="needle")
        await self.tagged(sql_storage, 6, tags={"client": "globex"}, endpoint="hay")
        await self.tagged(sql_storage, -5, tags={"client": "old"}, endpoint="needle")
        await self.tagged(sql_storage, 7, tags={"client": "busy"}, endpoint="needle", finished_at=None)

        scope = {"from_": T0, "to": T0 + timedelta(minutes=10), "now": T0 + timedelta(minutes=8)}
        counts = await sql_storage.get_facet_counts(username="anonymous", text_search="needle", **scope)

        assert counts["tags"] == {"client": {"acme": 1}}
        listed = await sql_storage.get_transaction_list(
            username="anonymous", text_search="needle", filters={"tag": {"client": ["acme"]}}, **scope
        )
        assert listed.meta["total"] == counts["tags"]["client"]["acme"]
