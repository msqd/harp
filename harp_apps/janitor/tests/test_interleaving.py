"""A janitor pass must give the connection back between batches (#1215).

The default in-memory SQLite database has one connection: a pass holding it for its whole scan
stalls every request that needs the database.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from prometheus_client import CollectorRegistry, Gauge
from sqlalchemy import insert, select

from harp.utils.testing.databases import parametrize_with_blob_storages_urls, parametrize_with_database_urls
from harp_apps.janitor import worker as janitor_worker
from harp_apps.janitor.settings import JanitorSettings
from harp_apps.janitor.tests import worker_with_grace
from harp_apps.storage.models import Blob as SqlBlob
from harp_apps.storage.models import blobs
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.types import IBlobStorage


async def assert_served_at_each_checkpoint(sql_storage: SqlStorage, monkeypatch, sweep, expected: int):
    served = []

    async def query_as_request():
        async with sql_storage.session_factory() as session:
            return (await session.execute(select(1))).scalar_one()

    async def checkpoint(delay):
        assert delay == 0
        # The duration is only a deadlock guard. Await the request while the sweep is paused.
        served.append(await asyncio.wait_for(query_as_request(), timeout=10))

    # Replace only the module's checkpoint seam, not asyncio.sleep for the whole process.
    monkeypatch.setattr(blobs, "asyncio", SimpleNamespace(sleep=checkpoint))
    await sweep()

    assert served == [1] * expected


@parametrize_with_blob_storages_urls("sql")
@pytest.mark.parametrize(
    ("pass_name", "expected_checkpoints"),
    [("delete_orphan_blobs", 5), ("compute_and_store_metrics", 3)],
)
async def test_request_completes_at_each_batch_checkpoint(
    sql_storage: SqlStorage, blob_storage: IBlobStorage, monkeypatch, pass_name: str, expected_checkpoints: int
):
    worker = worker_with_grace(sql_storage, blob_storage, JanitorSettings(), timedelta(0))
    monkeypatch.setattr(blobs, "_SCAN_BATCH", 2)
    monkeypatch.setattr(blobs, "_DELETE_CHUNK", 2)
    old = datetime.now(UTC) - timedelta(days=1)
    async with sql_storage.session_factory() as session:
        await session.execute(insert(SqlBlob), [{"id": f"{i:040d}", "data": b"x", "created_at": old} for i in range(3)])
        await session.commit()

    await assert_served_at_each_checkpoint(sql_storage, monkeypatch, getattr(worker, pass_name), expected_checkpoints)


@parametrize_with_blob_storages_urls("sql")
async def test_a_sweep_that_never_yields_is_caught(sql_storage: SqlStorage, blob_storage: IBlobStorage, monkeypatch):
    async def never_yields():
        async with sql_storage.session_factory() as session:
            await session.execute(select(SqlBlob.id))

    with pytest.raises(AssertionError):
        await assert_served_at_each_checkpoint(sql_storage, monkeypatch, never_yields, 1)


@parametrize_with_database_urls("sqlite")
@parametrize_with_blob_storages_urls("sql")
async def test_storage_gauges_follow_the_latest_pass(sql_storage: SqlStorage, blob_storage: IBlobStorage, monkeypatch):
    worker = worker_with_grace(sql_storage, blob_storage, JanitorSettings(), timedelta(0))
    registry = CollectorRegistry()
    gauges = {
        key: Gauge("harp_" + key.replace(".", "_"), key, registry=registry) for key in janitor_worker.PROMETHEUS_GAUGES
    }
    monkeypatch.setattr(janitor_worker, "PROMETHEUS_GAUGES", gauges)
    old = datetime.now(UTC) - timedelta(days=1)
    async with sql_storage.session_factory() as session:
        await session.execute(insert(SqlBlob), [{"id": "1" * 40, "data": b"x", "created_at": old}])
        await session.commit()

    await worker.compute_and_store_metrics()
    assert registry.get_sample_value("harp_storage_blobs") == 1
    assert registry.get_sample_value("harp_storage_blobs_orphans") == 1

    await worker.delete_orphan_blobs()
    await worker.compute_and_store_metrics()
    assert registry.get_sample_value("harp_storage_blobs") == 0
    assert registry.get_sample_value("harp_storage_blobs_orphans") == 0
