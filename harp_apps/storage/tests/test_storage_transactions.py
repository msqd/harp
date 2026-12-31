import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from harp.models import Transaction
from harp.utils.guids import generate_transaction_id_ksuid
from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.models import flags
from harp_apps.storage.services import sql
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin


class TestStorageTransactions(StorageTestFixtureMixin):
    @parametrize_with_database_urls()
    async def test_transaction_with_a_long_method_is_stored_truncated(self, sql_storage: SqlStorage):
        transaction = Transaction(
            id=generate_transaction_id_ksuid(),
            type="http",
            started_at=datetime.now(UTC),
            endpoint="api",
            extras={"method": "X" * 40},
        )
        await sql_storage.transactions.create(transaction)

        stored = await sql_storage.get_transaction(transaction.id, username="anonymous")

        assert stored is not None
        assert stored.extras["method"] == "X" * 16

    @parametrize_with_database_urls()
    async def test_transaction_with_a_16_character_method_is_stored_as_is(self, sql_storage: SqlStorage):
        transaction = Transaction(
            id=generate_transaction_id_ksuid(),
            type="http",
            started_at=datetime.now(UTC),
            endpoint="api",
            extras={"method": "X" * 16},
        )
        await sql_storage.transactions.create(transaction)

        stored = await sql_storage.get_transaction(transaction.id, username="anonymous")

        assert stored.extras["method"] == "X" * 16

    @parametrize_with_database_urls()
    async def test_get_transaction_has_messages(self, sql_storage: SqlStorage):
        t = await self.create_transaction(sql_storage, endpoint="foo")
        await self.create_message(sql_storage, transaction_id=t.id, kind="misc", summary="s", headers="h", body="b")

        transaction = await sql_storage.get_transaction(t.id, username="anonymous")

        assert len(transaction.messages) == 1

    @parametrize_with_database_urls()
    async def test_get_transaction_list_without_messages(self, sql_storage: SqlStorage):
        t = await self.create_transaction(sql_storage, endpoint="foo")
        await self.create_message(sql_storage, transaction_id=t.id, kind="misc", summary="s", headers="h", body="b")

        result = await sql_storage.get_transaction_list(username="anonymous", with_messages=False)

        assert result.meta["total"] == 1
        assert [x.id for x in result] == [t.id]
        assert result[0].messages == []

    async def test_get_transaction_list_uses_a_single_session(self, sql_storage: SqlStorage):
        t1 = await self.create_transaction(sql_storage, endpoint="foo")
        t2 = await self.create_transaction(sql_storage, endpoint="bar")
        for t in (t1, t2):
            await self.create_message(sql_storage, transaction_id=t.id, kind="misc", summary="s", headers="h", body="b")

        calls = {"n": 0}
        original_begin = sql_storage.begin

        def counting_begin(*args, **kwargs):
            calls["n"] += 1
            return original_begin(*args, **kwargs)

        sql_storage.begin = counting_begin
        result = await sql_storage.get_transaction_list(username="anonymous", with_messages=True)

        # the count and the page are read in a single session/transaction
        assert calls["n"] == 1
        assert result.meta["total"] == 2
        assert len(result) == 2

    async def test_get_transaction_list_with_tags(self, sql_storage: SqlStorage):
        t1 = await self.create_transaction(sql_storage, endpoint="foo")

        t2 = await self.create_transaction(sql_storage, endpoint="bar")

        t3 = await self.create_transaction(sql_storage, endpoint="baz")

        # messages
        await self.create_message(
            sql_storage,
            transaction_id=t1.id,
            kind="misc",
            summary="bal",
            headers="foo",
            body="foo",
        )
        await self.create_message(
            sql_storage,
            transaction_id=t2.id,
            kind="misc",
            summary="foo",
            headers="bar",
            body="baz",
        )
        await self.create_message(
            sql_storage,
            transaction_id=t3.id,
            kind="misc",
            summary="baz",
            headers="baz",
            body="baz",
        )

        # assert stuff
        transactions_bar = await sql_storage.get_transaction_list(
            username="anonymous", with_messages=True, text_search="bar"
        )
        assert len(transactions_bar) == 1

        assert transactions_bar[0].id == t2.id

        transactions_fo = await sql_storage.get_transaction_list(
            username="anonymous", with_messages=True, text_search="fo"
        )
        assert len(transactions_fo) == 2

        transactions_ba = await sql_storage.get_transaction_list(
            username="anonymous", with_messages=True, text_search="ba"
        )
        assert len(transactions_ba) == 3


class TestStorageSetUserFlag(StorageTestFixtureMixin):
    async def count_flags(self, sql_storage: SqlStorage, transaction_id: str) -> int:
        async with sql_storage.begin() as session:
            query = select(func.count()).where(flags.UserFlag.transaction_id == transaction_id)
            return (await session.execute(query)).scalar_one()

    @parametrize_with_database_urls()
    async def test_simultaneous_calls_store_one_flag(self, sql_storage: SqlStorage):
        await sql_storage.create_users(["alice"])
        transaction = await self.create_transaction(sql_storage)

        async with sql_storage.begin() as session:
            # The first call has written its flag, the second one starts before the first commits.
            user = await sql_storage.users.find_one_by_username("alice")
            session.add(flags.UserFlag(transaction_id=transaction.id, user_id=user.id, type=1))
            await session.flush()
            second = asyncio.create_task(
                sql_storage.set_user_flag(transaction_id=transaction.id, username="alice", flag=1)
            )
            await asyncio.sleep(0.2)
        await second

        assert await self.count_flags(sql_storage, transaction.id) == 1

    @parametrize_with_database_urls()
    async def test_another_constraint_error_surfaces(self, sql_storage: SqlStorage):
        await sql_storage.create_users(["alice"])
        transaction = await self.create_transaction(sql_storage)

        with pytest.raises(IntegrityError):
            await sql_storage.set_user_flag(transaction_id=transaction.id, username="alice", flag=None)

        assert await self.count_flags(sql_storage, transaction.id) == 0


class TestStorageTransactionsFlagFilter(StorageTestFixtureMixin):
    async def flagged_by(self, sql_storage: SqlStorage, *flaggers: tuple[str, ...]):
        """One transaction per tuple of usernames having it as favorite, oldest first; alice, bob and carol exist."""
        await sql_storage.create_users(["alice", "bob", "carol"])
        started_at = datetime(2026, 10, 1, 12, tzinfo=UTC)
        ids = []
        for minutes, usernames in enumerate(flaggers):
            transaction = await self.create_transaction(sql_storage, started_at=started_at + timedelta(minutes=minutes))
            for username in usernames:
                await sql_storage.set_user_flag(transaction_id=transaction.id, username=username, flag=1)
            ids.append(transaction.id)
        return ids

    async def listed(self, sql_storage: SqlStorage, *flags: str, username="alice", **kwargs):
        result = await sql_storage.get_transaction_list(username=username, filters={"flag": list(flags)}, **kwargs)
        return [transaction.id for transaction in result], result.meta["total"]

    @parametrize_with_database_urls()
    async def test_no_flag_only_looks_at_the_current_user_flags(self, sql_storage: SqlStorage):
        t1, t2, t3, t4 = await self.flagged_by(sql_storage, ("alice", "bob", "carol"), ("bob",), (), ("alice",))

        assert await self.listed(sql_storage, "NULL") == ([t3, t2], 2)

    @parametrize_with_database_urls()
    async def test_a_transaction_with_several_selected_flags_is_counted_once(
        self, sql_storage: SqlStorage, monkeypatch
    ):
        monkeypatch.setitem(flags.FLAGS_BY_NAME, "other", 2)
        monkeypatch.setitem(flags.FLAGS_BY_TYPE, 2, "other")
        t1, t2 = await self.flagged_by(sql_storage, ("alice",), ())
        await sql_storage.set_user_flag(transaction_id=t1, username="alice", flag=2)

        assert await self.listed(sql_storage, "favorite", "other") == ([t1], 1)

    @parametrize_with_database_urls()
    async def test_a_flag_of_another_type_does_not_match(self, sql_storage: SqlStorage, monkeypatch):
        monkeypatch.setitem(flags.FLAGS_BY_NAME, "other", 2)
        monkeypatch.setitem(flags.FLAGS_BY_TYPE, 2, "other")
        t1, t2 = await self.flagged_by(sql_storage, (), ())
        await sql_storage.set_user_flag(transaction_id=t1, username="alice", flag=2)

        assert await self.listed(sql_storage, "favorite") == ([], 0)
        assert await self.listed(sql_storage, "other") == ([t1], 1)
        # "no flag" means no flag of any type
        assert await self.listed(sql_storage, "favorite", "NULL") == ([t2], 1)

    @parametrize_with_database_urls()
    async def test_flag_or_none_with_flags_of_several_types(self, sql_storage: SqlStorage, monkeypatch):
        monkeypatch.setitem(flags.FLAGS_BY_NAME, "other", 2)
        monkeypatch.setitem(flags.FLAGS_BY_TYPE, 2, "other")
        both, other, others_favorite, others_other = await self.flagged_by(sql_storage, ("alice",), (), ("bob",), ())
        for transaction_id, username in (
            (both, "alice"),
            (other, "alice"),
            (others_favorite, "alice"),
            (others_other, "bob"),
        ):
            await sql_storage.set_user_flag(transaction_id=transaction_id, username=username, flag=2)

        assert await self.listed(sql_storage, "favorite", "NULL") == ([others_other, both], 2)
        assert await self.listed(sql_storage, "favorite", "other", "NULL") == (
            [others_other, others_favorite, other, both],
            4,
        )

    @parametrize_with_database_urls()
    async def test_two_flag_types_selected_among_three(self, sql_storage: SqlStorage, monkeypatch):
        for type_, name in ((2, "second"), (3, "third")):
            monkeypatch.setitem(flags.FLAGS_BY_NAME, name, type_)
            monkeypatch.setitem(flags.FLAGS_BY_TYPE, type_, name)
        types_by_transaction = ((), (1,), (2,), (3,), (2, 3), (1, 2, 3))
        ids = await self.flagged_by(sql_storage, *(() for _ in types_by_transaction))
        for transaction_id, types in zip(ids, types_by_transaction):
            for type_ in types:
                await sql_storage.set_user_flag(transaction_id=transaction_id, username="alice", flag=type_)
        none, first, second, third, second_and_third, all_three = ids

        assert await self.listed(sql_storage, "favorite", "second", "NULL") == (
            [all_three, second_and_third, second, first, none],
            5,
        )
        assert await self.listed(sql_storage, "favorite", "second") == (
            [all_three, second_and_third, second, first],
            4,
        )

    @parametrize_with_database_urls("postgresql")
    async def test_the_absence_of_flags_is_planned_as_a_hash_lookup(self, sql_storage: SqlStorage):
        """Flags are never joined to transactions: they are read once into a hash, then each transaction is looked up in
        it. A join or an unhashed SubPlan can compare every transaction with every flag. The plan must be the same with
        few and many flags, with statistics absent, right and outdated, and with little memory."""
        await self.flagged_by(sql_storage, ("alice",), ("bob",), ())
        sql_storage.install_debugging_instrumentation()
        for selection in (("NULL",), ("favorite", "NULL")):
            await self.listed(sql_storage, *selection)
        filtered = ("FROM transactions", "trans_user_flags")
        counts_and_pages = [query for query in sql_storage.sql_queries if all(part in query for part in filtered)]
        assert len(counts_and_pages) == 4

        async with sql_storage.engine.connect() as connection:

            async def check_plans(state):
                for query in counts_and_pages:
                    plan = "\n".join((await connection.execute(text("EXPLAIN " + query))).scalars())
                    lookups = "\n".join(line for line in plan.splitlines() if "Filter:" in line)
                    assert lookups.count("hashed SubPlan") == lookups.count("SubPlan") > 0, (state, plan)
                    assert "Join" not in plan and "Nested Loop" not in plan, (state, plan)

            await connection.execute(text("SET work_mem = '64kB'"))
            await check_plans("few flags, no statistics")
            await connection.execute(text("ANALYZE"))
            await check_plans("few flags")
            await connection.execute(
                text(
                    "INSERT INTO transactions (id, type, started_at, finished_at)"
                    " SELECT 'many-' || i, 'http', now(), now() FROM generate_series(1, 5000) i"
                )
            )
            await connection.execute(
                text(
                    "INSERT INTO trans_user_flags (type, user_id, transaction_id) SELECT 1, users.id, transactions.id"
                    " FROM users, transactions WHERE username = 'alice' AND transactions.id LIKE 'many-%'"
                )
            )
            await check_plans("many flags, statistics of few")
            await connection.execute(text("ANALYZE"))
            await check_plans("many flags")
            await connection.execute(text("DELETE FROM trans_user_flags WHERE transaction_id LIKE 'many-%'"))
            await check_plans("few flags, statistics of many")

    @parametrize_with_database_urls()
    async def test_one_flag_and_flag_or_none_among_three_users(self, sql_storage: SqlStorage):
        t1, t2, t3, t4 = await self.flagged_by(sql_storage, ("alice", "bob", "carol"), ("bob",), (), ("alice",))

        assert await self.listed(sql_storage, "favorite") == ([t4, t1], 2)
        assert await self.listed(sql_storage, "favorite", "NULL") == ([t4, t3, t2, t1], 4)
        assert await self.listed(sql_storage, "NULL", username="bob") == ([t4, t3], 2)
        assert await self.listed(sql_storage, "NULL", username="carol") == ([t4, t3, t2], 3)
        # no box checked: no filtering at all
        assert await self.listed(sql_storage) == ([t4, t3, t2, t1], 4)

    @parametrize_with_database_urls()
    async def test_rows_show_the_current_user_flags_only(self, sql_storage: SqlStorage):
        await self.flagged_by(sql_storage, ("alice", "bob"), ("bob",))

        result = await sql_storage.get_transaction_list(username="alice", filters={"flag": ["favorite", "NULL"]})

        assert [transaction.extras["flags"] for transaction in result] == [[], ["favorite"]]

    @parametrize_with_database_urls()
    async def test_nothing_flagged_and_a_user_without_flags(self, sql_storage: SqlStorage):
        t1, t2 = await self.flagged_by(sql_storage, (), ())

        assert await self.listed(sql_storage, "NULL") == ([t2, t1], 2)
        assert await self.listed(sql_storage, "favorite") == ([], 0)

        await sql_storage.set_user_flag(transaction_id=t1, username="bob", flag=1)

        assert await self.listed(sql_storage, "NULL") == ([t2, t1], 2)
        assert await self.listed(sql_storage, "favorite") == ([], 0)

    @parametrize_with_database_urls()
    async def test_anonymous_has_its_own_flags(self, sql_storage: SqlStorage):
        t1, t2, t3 = await self.flagged_by(sql_storage, ("anonymous", "alice"), ("alice",), ())

        assert await self.listed(sql_storage, "favorite", username="anonymous") == ([t1], 1)
        assert await self.listed(sql_storage, "NULL", username="anonymous") == ([t3, t2], 2)

    @parametrize_with_database_urls()
    async def test_an_unknown_flag_matches_nothing(self, sql_storage: SqlStorage):
        t1, t2 = await self.flagged_by(sql_storage, ("alice",), ())

        assert await self.listed(sql_storage, "nope") == ([], 0)
        assert await self.listed(sql_storage, "nope", "NULL") == ([t2], 1)

    @parametrize_with_database_urls()
    async def test_pages_are_full_and_the_total_counts_transactions(self, sql_storage: SqlStorage, monkeypatch):
        monkeypatch.setattr(sql, "PAGE_SIZE", 2)
        everyone = ("alice", "bob", "carol")
        t1, t2, t3, t4, t5 = await self.flagged_by(sql_storage, (), everyone, everyone, ("bob", "carol"), everyone)

        flag_or_none = ("favorite", "NULL")
        assert await self.listed(sql_storage, *flag_or_none, page=1) == ([t5, t4], 5)
        assert await self.listed(sql_storage, *flag_or_none, page=2) == ([t3, t2], 5)
        assert await self.listed(sql_storage, *flag_or_none, page=3) == ([t1], 5)
        assert await self.listed(sql_storage, *flag_or_none, page=4) == ([], 5)
        assert await self.listed(sql_storage, *flag_or_none, page=2, cursor=t4) == ([t2, t1], 4)
        assert await self.listed(sql_storage, "NULL", page=1) == ([t4, t1], 2)

    @parametrize_with_database_urls()
    async def test_transactions_in_progress_are_counted_once(self, sql_storage: SqlStorage):
        await self.flagged_by(sql_storage)
        running = await self.create_transaction(sql_storage, finished_at=None)
        for username in ("alice", "bob", "carol"):
            await sql_storage.set_user_flag(transaction_id=running.id, username=username, flag=1)

        for flags_, expected in ((["favorite", "NULL"], 1), (["favorite"], 1), (["NULL"], 0)):
            result = await sql_storage.get_transaction_list(username="alice", filters={"flag": flags_})
            assert result.meta["in_progress"] == expected

    @parametrize_with_database_urls()
    async def test_the_list_agrees_with_the_facet_counts(self, sql_storage: SqlStorage):
        await self.flagged_by(sql_storage, ("alice", "bob", "carol"), ("bob", "anonymous"), (), ("alice",))

        for username in ("alice", "bob", "carol", "anonymous"):
            counts = (await sql_storage.get_facet_counts(username=username))["flag"]
            for value in ("favorite", "NULL"):
                assert (await self.listed(sql_storage, value, username=username))[1] == counts.get(value, 0)

    @parametrize_with_database_urls()
    async def test_combines_with_the_other_filters(self, sql_storage: SqlStorage):
        await sql_storage.create_users(["alice", "bob"])
        matching = {"endpoint": "api", "extras": {"method": "GET", "status_class": "2xx"}, "tags": {"env": "prod"}}
        ids = {}
        for name, overrides in {
            "match": {},
            "endpoint": {"endpoint": "other"},
            "method": {"extras": {"method": "POST", "status_class": "2xx"}},
            "status": {"extras": {"method": "GET", "status_class": "5xx"}},
            "tag": {"tags": {"env": "dev"}},
            "text": {},
            "flagged": {},
        }.items():
            values = {**matching, **overrides}
            tags = values.pop("tags")
            transaction = await self.create_transaction(sql_storage, **values)
            await sql_storage.transactions.set_tags(transaction, tags)
            summary = "hay" if name == "text" else "needle"
            await self.create_message(
                sql_storage, transaction_id=transaction.id, kind="misc", summary=summary, headers="h", body="b"
            )
            await sql_storage.set_user_flag(transaction_id=transaction.id, username="bob", flag=1)
            ids[name] = transaction.id
        await sql_storage.set_user_flag(transaction_id=ids["flagged"], username="alice", flag=1)

        others = {"endpoint": ["api"], "method": ["GET"], "status": ["2xx"], "tag": {"env": ["prod"]}}
        for flag, expected in (("NULL", "match"), ("favorite", "flagged")):
            result = await sql_storage.get_transaction_list(
                username="alice", filters={**others, "flag": [flag]}, text_search="needle"
            )
            assert ([t.id for t in result], result.meta["total"]) == ([ids[expected]], 1)
