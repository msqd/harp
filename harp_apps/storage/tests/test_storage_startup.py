import asyncio
import gc
import logging

import pytest
from sqlalchemy import select

from harp_apps.storage.models import User as SqlUser
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.settings import StorageSettings


@pytest.fixture
def storage(sql_engine, sql_blob_storage) -> SqlStorage:
    settings = StorageSettings(url=sql_engine.url.render_as_string(hide_password=False))
    return SqlStorage(sql_engine, blob_storage=sql_blob_storage, settings=settings)


def errors(caplog):
    return [record for record in caplog.records if record.levelno >= logging.ERROR]


@pytest.fixture
def created(storage, monkeypatch):
    """Usernames whose creation went through, as read back before the engine is disposed."""
    result, create_users = [], storage.create_users

    async def create_users_and_record(users):
        await create_users(users)
        async with storage.session_factory() as session:
            result.extend(
                (await session.execute(select(SqlUser.username).where(SqlUser.username.in_(users)))).scalars()
            )

    monkeypatch.setattr(storage, "create_users", create_users_and_record)
    return result


async def test_users_requested_before_the_storage_is_ready_are_created(storage, created):
    await storage.create_users_once_ready(["admin"])
    await storage.initialize()
    created.clear()  # initialize() creates the anonymous user itself
    await storage.finalize()

    assert created == ["admin"]


async def test_stop_before_ready_ends_the_pending_creation(storage, created, caplog):
    await storage.create_users_once_ready(["admin"])

    await asyncio.wait_for(storage.finalize(), timeout=5)
    gc.collect()

    assert errors(caplog) == []
    assert created == []


async def test_users_requested_after_the_stop_are_ignored(storage, created):
    await storage.initialize()
    created.clear()
    await storage.finalize()

    running = asyncio.all_tasks()
    await storage.create_users_once_ready(["admin"])

    assert asyncio.all_tasks() == running  # nothing left to run against the disposed engine
    assert created == []


async def test_failure_to_create_users_is_logged(storage, caplog, monkeypatch):
    await storage.initialize()

    async def fail(users):
        raise RuntimeError("no such table: users")

    monkeypatch.setattr(storage, "create_users", fail)
    await storage.create_users_once_ready(["admin"])
    await storage.finalize()

    (record,) = errors(caplog)
    assert "no such table: users" in record.getMessage()
