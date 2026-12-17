from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from alembic import command
from ksuid import KsuidMs
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.engines.sql_engine import SQLAlchemyEngine
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.utils.migrations import create_alembic_config, do_migrate
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin

END = datetime(2026, 12, 17, 14, 50, tzinfo=UTC)


async def skip_without_icu(url):
    probe = create_async_engine(url.render_as_string(hide_password=False))
    try:
        async with probe.connect() as conn:
            version = (await conn.execute(text("SHOW server_version_num"))).scalar_one()
    finally:
        await probe.dispose()
    if int(version) < 150000:
        pytest.skip("ICU database collation needs PostgreSQL 15+")


@pytest.fixture
async def sql_engine(database_url, test_id):
    """Like the shared fixture, but the database compares text with a linguistic (ICU) collation, as most production
    PostgreSQL installs (en_US.utf8) do, where the shared one gets the byte-order collation of the test image."""
    url = make_url(database_url)
    await skip_without_icu(url)
    db_name = f"test_{test_id}"
    admin = create_async_engine(url.render_as_string(hide_password=False), isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(
            text(f"CREATE DATABASE {db_name} TEMPLATE template0 LOCALE_PROVIDER icu ICU_LOCALE 'en-US' LOCALE 'C'")
        )
    engine = SQLAlchemyEngine.from_url(url.set(database=db_name).render_as_string(hide_password=False))
    try:
        alembic_cfg = create_alembic_config(engine.url.render_as_string(hide_password=False))
        await do_migrate(engine, migrator=partial(command.upgrade, alembic_cfg, "head"))
        yield engine
    finally:
        await engine.dispose()
        async with admin.connect() as conn:
            await conn.execute(text(f"DROP DATABASE {db_name}"))
        await admin.dispose()


class TestCursorWithLinguisticCollation(StorageTestFixtureMixin):
    @parametrize_with_database_urls("postgresql")
    async def test_filtered_second_page_is_not_truncated(self, sql_storage: SqlStorage):
        # hourly ids over 10 days straddle the Z -> a boundary of the 3rd id character, where linguistic and byte
        # order differ
        errors = []  # newest first
        for hour in range(240):
            at = END - timedelta(hours=hour, minutes=1)
            created = await self.create_transaction(
                sql_storage, id=str(KsuidMs(datetime=at)), started_at=at, extras={"status_class": "5xx"}
            )
            errors.append(created.id)
        for second in range(300):
            at = END - timedelta(seconds=second)
            await self.create_transaction(
                sql_storage, id=str(KsuidMs(datetime=at)), started_at=at, extras={"status_class": "2xx"}
            )
        filters = {"status": ["5xx"]}

        first = await sql_storage.get_transaction_list(username="anonymous", filters=filters, page=1)
        second = await sql_storage.get_transaction_list(
            username="anonymous", filters=filters, page=2, cursor=first[0].id
        )

        assert first.meta["total"] == 240
        assert second.meta["total"] == 240
        assert len(second) == 40
        assert not {t.id for t in first} & {t.id for t in second}
        assert [t.id for t in first] + [t.id for t in second] == errors[:80]

    @parametrize_with_database_urls("postgresql")
    async def test_ids_differing_by_case_order_like_the_cursor(self, sql_storage: SqlStorage):
        # same started_at: the id tie-break must use the order the cursor uses, not the collation's (a < A < b)
        lower, upper = "t" + "a" * 26, "t" + "a" * 25 + "A"
        for id_ in (lower, upper):
            await self.create_transaction(sql_storage, id=id_, started_at=END)

        first = await sql_storage.get_transaction_list(username="anonymous", page=1)
        second = await sql_storage.get_transaction_list(username="anonymous", page=2, cursor=first[0].id)

        assert [t.id for t in first] == [lower, upper]
        assert second.meta["total"] == 2
