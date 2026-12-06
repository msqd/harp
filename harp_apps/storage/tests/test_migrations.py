import pytest
from sqlalchemy import inspect

from harp_apps.storage.utils.testing.sql import run_cli_migrate_command


async def test_migrations(database_url):
    result = await run_cli_migrate_command(database_url)
    if result.exit_code != 0:
        print(result.output)
    assert result.exit_code == 0


async def test_ttfb_column_is_added_and_dropped_by_its_migration(sql_engine):
    if sql_engine.dialect.name == "sqlite":
        pytest.skip("sqlite schema is created from the models, not by alembic")

    async def transaction_columns():
        async with sql_engine.connect() as conn:
            return await conn.run_sync(lambda sync: {c["name"] for c in inspect(sync).get_columns("transactions")})

    url = sql_engine.url.render_as_string(hide_password=False)
    assert "ttfb" in await transaction_columns()

    assert (await run_cli_migrate_command(url, operation="down", revision="c5e8b2d41f73")).exit_code == 0
    assert "ttfb" not in await transaction_columns()

    assert (await run_cli_migrate_command(url, operation="up", revision="head")).exit_code == 0
    assert "ttfb" in await transaction_columns()


async def _tag_value_index_columns(sql_engine):
    async with sql_engine.connect() as conn:
        indexes = await conn.run_sync(lambda sync: inspect(sync).get_indexes("trans_tag_values"))
    return [index["column_names"] for index in indexes]


async def test_tag_values_are_indexed_by_value_then_transaction(sql_engine):
    assert ["value_id", "transaction_id"] in await _tag_value_index_columns(sql_engine)


async def test_tag_value_index_is_added_and_dropped_by_its_migration(sql_engine):
    if sql_engine.dialect.name == "sqlite":
        pytest.skip("sqlite schema is created from the models, not by alembic")

    url = sql_engine.url.render_as_string(hide_password=False)

    assert (await run_cli_migrate_command(url, operation="down", revision="d7a3f19c6e58")).exit_code == 0
    assert ["value_id", "transaction_id"] not in await _tag_value_index_columns(sql_engine)

    assert (await run_cli_migrate_command(url, operation="up", revision="head")).exit_code == 0
    assert ["value_id", "transaction_id"] in await _tag_value_index_columns(sql_engine)


async def _message_kind_length(sql_engine):
    async with sql_engine.connect() as conn:
        columns = await conn.run_sync(lambda sync: inspect(sync).get_columns("messages"))
    return next(column["type"].length for column in columns if column["name"] == "kind")


async def test_message_kind_holds_forwarded_request(sql_engine):
    assert await _message_kind_length(sql_engine) >= len("forwarded-request")


async def test_message_kind_widening_is_applied_and_reverted_by_its_migration(sql_engine):
    if sql_engine.dialect.name == "sqlite":
        pytest.skip("sqlite schema is created from the models, not by alembic")

    url = sql_engine.url.render_as_string(hide_password=False)

    assert (await run_cli_migrate_command(url, operation="down", revision="e4b8a60d3f19")).exit_code == 0
    assert await _message_kind_length(sql_engine) == 10

    assert (await run_cli_migrate_command(url, operation="up", revision="head")).exit_code == 0
    assert await _message_kind_length(sql_engine) >= len("forwarded-request")
