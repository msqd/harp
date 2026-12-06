import sqlite3
from functools import partial

import pytest
from alembic import command
from sqlalchemy.ext.asyncio import create_async_engine

from harp_apps.storage.models import Base
from harp_apps.storage.utils.migrations import (
    OutdatedSchemaError,
    create_alembic_config,
    ensure_schema_is_current,
)


async def _create_sqlite_file(path, *, drop_transactions_markers=False, drop_transactions_ttfb=False):
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    if drop_transactions_markers:
        # shape of a file written by 0.11, before transactions.markers
        with sqlite3.connect(path) as conn:
            conn.execute("ALTER TABLE transactions DROP COLUMN markers")
    if drop_transactions_ttfb:
        # shape of a file written by 0.13, before transactions.ttfb
        with sqlite3.connect(path) as conn:
            conn.execute("ALTER TABLE transactions DROP COLUMN ttfb")


async def test_current_sqlite_file_is_accepted(tmp_path):
    path = tmp_path / "current.db"
    await _create_sqlite_file(path)

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    await ensure_schema_is_current(engine)
    await engine.dispose()


async def test_0_11_sqlite_file_is_refused_with_options(tmp_path):
    path = tmp_path / "old.db"
    await _create_sqlite_file(path, drop_transactions_markers=True)

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    with pytest.raises(OutdatedSchemaError) as exc_info:
        await ensure_schema_is_current(engine)
    await engine.dispose()

    message = str(exc_info.value)
    assert str(path) in message
    assert "outdated" in message
    assert "transactions.markers" in message
    assert f"rm {path}" in message
    assert f"harp-proxy db:reset --set storage.url=sqlite+aiosqlite:///{path}" in message


async def test_database_behind_alembic_head_is_refused(sql_engine):
    if sql_engine.dialect.name == "sqlite":
        pytest.skip("sqlite schema is checked against the models, not alembic")

    await ensure_schema_is_current(sql_engine)

    alembic_cfg = create_alembic_config(sql_engine.url.render_as_string(hide_password=False))
    from concurrent.futures import ThreadPoolExecutor
    import asyncio

    with ThreadPoolExecutor() as executor:
        await asyncio.get_running_loop().run_in_executor(executor, partial(command.downgrade, alembic_cfg, "-1"))

    with pytest.raises(OutdatedSchemaError) as exc_info:
        await ensure_schema_is_current(sql_engine)

    assert "outdated" in str(exc_info.value)
    assert "harp-proxy db:migrate up head --set storage.url=" in str(exc_info.value)


async def _build_system(path):
    from harp.config import ConfigurationBuilder

    settings = {"applications": ["storage"], "storage": {"url": f"sqlite+aiosqlite:///{path}"}}
    return await ConfigurationBuilder(settings, use_default_applications=False).abuild_system(
        validate_dependencies=False
    )


async def test_startup_upgrades_0_11_sqlite_file_in_place(tmp_path):
    path = tmp_path / "old.db"
    await _create_sqlite_file(path, drop_transactions_markers=True)

    system = await _build_system(path)
    await system.dispose()

    with sqlite3.connect(path) as conn:
        assert "markers" in {row[1] for row in conn.execute("PRAGMA table_info(transactions)")}


async def test_startup_accepts_current_sqlite_file(tmp_path):
    path = tmp_path / "current.db"
    await _create_sqlite_file(path)

    system = await _build_system(path)
    await system.dispose()


async def test_0_13_sqlite_file_is_upgraded_in_place_keeping_its_transactions(tmp_path):
    path = tmp_path / "old.db"
    await _create_sqlite_file(path, drop_transactions_ttfb=True)
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO transactions (id, type, started_at, elapsed, tpdex) "
            "VALUES ('tx-old', 'http', '2026-01-01 00:00:00', 12.0, 99)"
        )

    system = await _build_system(path)
    await system.dispose()

    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT elapsed, tpdex, ttfb FROM transactions WHERE id = 'tx-old'").fetchall() == [
            (12.0, 99, None)
        ]
