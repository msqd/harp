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
