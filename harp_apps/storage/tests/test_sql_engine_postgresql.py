from datetime import UTC, datetime, timedelta

import pytest
from pydantic_core import MultiHostUrl
from sqlalchemy import make_url, text

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.engines import SQLAlchemyEngine
from harp_apps.storage.engines.sql_engine import create_async_engine
from harp_apps.storage.services.blob_storages.sql import SqlBlobStorage
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin
from harp_apps.storage.utils.testing.timezones import postgresql_time_zone, show


def _url(engine):
    return engine.url.render_as_string(hide_password=False)


@parametrize_with_database_urls("postgresql")
@pytest.mark.parametrize("level", ["server", "database", "role"])
@pytest.mark.parametrize("scheme", ["postgresql", "postgresql+asyncpg"])
async def test_sessions_run_in_utc_whatever_the_time_zone_of_postgresql(sql_engine, level, scheme):
    url = make_url(_url(sql_engine)).set(drivername=scheme).render_as_string(hide_password=False)

    async with postgresql_time_zone(sql_engine, "Europe/Paris", level=level):
        engine = SQLAlchemyEngine.from_url(StorageSettings(url=url).url)
        try:
            assert await show(engine, "timezone") == "UTC"
        finally:
            await engine.dispose()


@parametrize_with_database_urls("postgresql")
async def test_the_server_settings_of_the_operator_are_kept(sql_engine):
    server_settings = {"timezone": "Asia/Kolkata", "application_name": "operator"}
    engine = create_async_engine(_url(sql_engine), connect_args={"server_settings": server_settings})
    try:
        assert await show(engine, "timezone") == "Asia/Kolkata"
        assert await show(engine, "application_name") == "operator"
    finally:
        await engine.dispose()


@parametrize_with_database_urls("postgresql")
async def test_other_server_settings_do_not_drop_the_utc_pin(sql_engine):
    async with postgresql_time_zone(sql_engine, "Europe/Paris"):
        engine = create_async_engine(
            _url(sql_engine), connect_args={"server_settings": {"application_name": "operator"}}
        )
        try:
            assert await show(engine, "timezone") == "UTC"
            assert await show(engine, "application_name") == "operator"
        finally:
            await engine.dispose()


async def test_sqlite_gets_no_server_settings(tmp_path):
    # aiosqlite refuses to connect with an argument it does not know
    engine = SQLAlchemyEngine.from_url(MultiHostUrl(f"sqlite+aiosqlite:///{tmp_path}/harp.db"))
    try:
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT 1"))).scalar_one() == 1
    finally:
        await engine.dispose()


class TestStoredData(StorageTestFixtureMixin):
    @parametrize_with_database_urls("postgresql")
    async def test_dates_stored_by_a_session_out_of_utc_read_the_same_instants(self, sql_engine, sql_storage):
        started_at = datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
        before = create_async_engine(_url(sql_engine), connect_args={"server_settings": {"timezone": "Europe/Paris"}})
        try:
            storage = SqlStorage(
                before, blob_storage=SqlBlobStorage(before), settings=StorageSettings(url=_url(before))
            )
            await storage.initialize()
            await self.create_transaction(storage, started_at=started_at)
        finally:
            await before.dispose()

        transactions = await sql_storage.get_transaction_list(
            username="anonymous", from_=started_at, to=started_at + timedelta(seconds=1)
        )

        assert [transaction.started_at for transaction in transactions] == [started_at]

    @parametrize_with_database_urls("postgresql")
    async def test_every_date_is_stored_with_its_time_zone(self, sql_engine):
        async with sql_engine.connect() as conn:
            types = await conn.execute(
                text(
                    "SELECT DISTINCT data_type FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND data_type LIKE 'timestamp%'"
                )
            )

            assert types.scalars().all() == ["timestamp with time zone"]
