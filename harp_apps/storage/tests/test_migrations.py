import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.storage.models import Base
from harp_apps.storage.optionals.pg_trgm import PgTrgmOptional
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


async def _transaction_columns(sql_engine):
    async with sql_engine.connect() as conn:
        return await conn.run_sync(lambda sync: {c["name"] for c in inspect(sync).get_columns("transactions")})


async def test_remote_column_is_added_and_dropped_by_its_migration(sql_engine):
    if sql_engine.dialect.name == "sqlite":
        pytest.skip("sqlite schema is created from the models, not by alembic")

    url = sql_engine.url.render_as_string(hide_password=False)
    assert "x_remote" in await _transaction_columns(sql_engine)

    assert (await run_cli_migrate_command(url, operation="down", revision="e4b8a60d3f19")).exit_code == 0
    assert "x_remote" not in await _transaction_columns(sql_engine)

    assert (await run_cli_migrate_command(url, operation="up", revision="head")).exit_code == 0
    assert "x_remote" in await _transaction_columns(sql_engine)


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

    assert (await run_cli_migrate_command(url, operation="down", revision="f2c6a9d85b14")).exit_code == 0
    assert await _message_kind_length(sql_engine) == 10

    assert (await run_cli_migrate_command(url, operation="up", revision="head")).exit_code == 0
    assert await _message_kind_length(sql_engine) >= len("forwarded-request")


async def test_downgrade_deletes_the_forwarded_messages_and_keeps_the_others(sql_engine):
    if sql_engine.dialect.name == "sqlite":
        pytest.skip("sqlite schema is created from the models, not by alembic")

    url = sql_engine.url.render_as_string(hide_password=False)
    async with sql_engine.begin() as conn:
        await conn.execute(text("INSERT INTO transactions (id, type, started_at) VALUES ('t1', 'http', now())"))
        for kind in ("request", "forwarded-request", "response"):
            await conn.execute(
                text("INSERT INTO messages (kind, summary, created_at, transaction_id) VALUES (:k, 's', now(), 't1')"),
                {"k": kind},
            )

    assert (await run_cli_migrate_command(url, operation="down", revision="f2c6a9d85b14")).exit_code == 0

    async with sql_engine.connect() as conn:
        kinds = (await conn.execute(text("SELECT kind FROM messages ORDER BY id"))).scalars().all()
    assert kinds == ["request", "response"]


async def _migrate(sql_engine, operation, revision):
    url = sql_engine.url.render_as_string(hide_password=False)
    result = await run_cli_migrate_command(url, operation=operation, revision=revision)
    assert result.exit_code == 0, result.output


@parametrize_with_database_urls("postgresql")
async def test_down_base_then_up_head(sql_engine):
    async def tables():
        async with sql_engine.connect() as conn:
            return set(await conn.run_sync(lambda sync: inspect(sync).get_table_names()))

    await _migrate(sql_engine, "down", "base")
    assert await tables() == {"alembic_version"}

    await _migrate(sql_engine, "up", "head")
    assert await tables() == {"alembic_version", *Base.metadata.tables}


# Differences between the models and a migrated database that are expected.
TOLERATED_INDEXES = {
    # Created on demand by `harp-proxy db:feature add pg_trgm`, only on PostgreSQL: not in the models.
    "messages_summary_gin",
    "transactions_endpoint_gin",
}


async def _schema_differences(sql_engine):
    def is_compared(obj, name, type_, reflected, compare_to):
        return not (type_ == "index" and reflected and name in TOLERATED_INDEXES)

    def compare(sync):
        context = MigrationContext.configure(sync, opts={"include_object": is_compared})
        return compare_metadata(context, Base.metadata)

    async with sql_engine.connect() as conn:
        return await conn.run_sync(compare)


@parametrize_with_database_urls("postgresql")
async def test_migrated_schema_matches_the_models(sql_engine):
    pg_trgm = PgTrgmOptional(sql_engine.url)
    try:
        await pg_trgm.install()
    finally:
        await pg_trgm.engine.dispose()

    assert await _schema_differences(sql_engine) == []


@parametrize_with_database_urls("postgresql")
async def test_unique_constraints_are_dropped_when_foreign_keys_depend_on_them(sql_engine):
    await _migrate(sql_engine, "down", "f2c9d84a7b10")
    async with sql_engine.begin() as conn:
        # pg_dump restores users_id_key before users_pkey, and the foreign key uses the first one it finds.
        for statement in (
            "ALTER TABLE users DROP CONSTRAINT users_pkey CASCADE",
            "ALTER TABLE trans_user_flags ADD CONSTRAINT trans_user_flags_user_id_fkey "
            "FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE",
            "ALTER TABLE users ADD CONSTRAINT users_pkey PRIMARY KEY (id)",
        ):
            await conn.execute(text(statement))

    await _migrate(sql_engine, "up", "head")

    assert await _schema_differences(sql_engine) == []


@parametrize_with_database_urls("postgresql")
async def test_upgrade_from_the_initial_revision_keeps_the_rows(sql_engine):
    await _migrate(sql_engine, "down", "base")
    await _migrate(sql_engine, "up", "248285939c4c")
    async with sql_engine.begin() as conn:
        for statement in (
            "INSERT INTO blobs (id, data, content_type) VALUES ('b1', 'body', 'text/plain')",
            "INSERT INTO metrics (name) VALUES ('m')",
            "INSERT INTO metric_values (metric_id, value) VALUES (1, 42)",
            "INSERT INTO users (username) VALUES ('alice')",
            "INSERT INTO transactions (id, type, endpoint, started_at, finished_at, elapsed, apdex, x_method) "
            "VALUES ('t1', 'http', 'api', now(), now(), 1.5, 93, 'GET')",
            "INSERT INTO messages (kind, summary, headers, body, created_at, transaction_id) "
            "VALUES ('request', 'GET / HTTP/1.1', 'b1', 'b1', now(), 't1')",
            "INSERT INTO tags (name) VALUES ('env')",
            "INSERT INTO tag_values (tag_id, value) VALUES (1, 'prod')",
            "INSERT INTO trans_tag_values (transaction_id, value_id) VALUES ('t1', 1)",
            "INSERT INTO trans_user_flags (type, user_id, transaction_id) VALUES (1, 1, 't1')",
        ):
            await conn.execute(text(statement))

    async def rows():
        async with sql_engine.connect() as conn:
            return {
                table: dict((await conn.execute(text(f"SELECT * FROM {table}"))).mappings().one())
                for table in Base.metadata.tables
            }

    before = await rows()
    before["transactions"]["tpdex"] = before["transactions"].pop("apdex")

    await _migrate(sql_engine, "up", "head")
    await sql_engine.dispose()  # its connections cached statements for the former columns

    after = await rows()
    assert {table: {column: after[table][column] for column in row} for table, row in before.items()} == before
