import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import freezegun
import pytest
from prometheus_client import REGISTRY
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp.models import Transaction
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.utils.guids import generate_transaction_id_ksuid
from harp_apps.proxy.events import (
    EVENT_TRANSACTION_MESSAGE,
    EVENT_TRANSACTION_STARTED,
    HttpMessageEvent,
    TransactionEvent,
)
from harp_apps.storage import constants
from harp_apps.storage.types import DroppedAlreadyRecorded
from harp_apps.storage.worker import DROPPED_KINDS, StorageAsyncWorkerQueue


def dropped(kind: str) -> float:
    return REGISTRY.get_sample_value("harp_dropped_total", {"kind": kind}) or 0.0


class Clock:
    """Stands in for the event loop clock, so a hold is tested without sleeping."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float):
        self.now += seconds


@pytest.fixture(autouse=True)
def no_idle_tick(monkeypatch):
    """The idle tick fires on real time: tests drive the hooks themselves, so it must not interleave."""
    monkeypatch.setattr(StorageAsyncWorkerQueue, "idle_interval", None)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def worker(clock):
    worker = StorageAsyncWorkerQueue(MagicMock(), AsyncMock(), AsyncMock())
    worker.clock = clock
    worker.dispatcher = AsyncEventDispatcher()
    worker.register_events(worker.dispatcher)
    yield worker
    await worker.close()


@pytest.fixture
async def stall(worker):
    """Returns a coroutine function that queues an item blocking the consumer until the event it returns is set.

    Every stall is released at teardown, so a failing test does not hang the worker's close.
    """
    releases = []

    async def queue_stall(on_start=None) -> asyncio.Event:
        release = asyncio.Event()

        async def stalled():
            if on_start:
                on_start.set()
            await release.wait()

        await worker.push(stalled)
        releases.append(release)
        return release

    yield queue_stall
    for release in releases:
        release.set()


async def fill(worker, size: int):
    """Queues ``size`` items that do nothing."""

    async def noop():
        pass

    for _ in range(size):
        await worker.push(noop)


@pytest.fixture
def backlog(worker, stall, clock):
    """Returns a coroutine function that stalls the consumer and queues ``size`` items behind it.

    The backlog is held for the pressure hold unless ``held=False``.
    """

    async def build(size: int, *, held: bool = True):
        await stall()
        await asyncio.sleep(0)  # consumer is now stuck on the first item
        await fill(worker, size)
        if held:
            clock.advance(worker.pressure_hold)

    return build


def backlog_gauge(worker) -> float:
    return REGISTRY.get_sample_value("harp_async_worker_queue_backlog", {"queue_id": str(id(worker))})


def new_transaction() -> Transaction:
    return Transaction(id=generate_transaction_id_ksuid(), type="http", endpoint="/test", started_at=datetime.now(UTC))


async def start(worker, transaction):
    await worker.dispatcher.adispatch(EVENT_TRANSACTION_STARTED, TransactionEvent(transaction=transaction))


async def message(worker, transaction):
    event = HttpMessageEvent(transaction=transaction, message=HttpRequest(method="GET", path="/", body=b"x"))
    await worker.dispatcher.adispatch(EVENT_TRANSACTION_MESSAGE, event)


async def test_dropped_transactions_are_counted_and_warned(worker, backlog, caplog):
    await backlog(10_000)
    before = dropped("transactions")

    with caplog.at_level(logging.WARNING):
        await start(worker, new_transaction())

    assert dropped("transactions") == before + 1
    assert "'transactions': 1" in caplog.text


async def test_dropped_messages_are_counted(worker, backlog):
    await backlog(1000)
    before = dropped("messages")
    transaction = new_transaction()

    await start(worker, transaction)
    await message(worker, transaction)

    assert dropped("messages") == before + 1


async def test_dropped_bodies_are_counted(worker, backlog):
    await backlog(100)
    before_bodies = dropped("bodies")
    transaction = new_transaction()

    await message(worker, transaction)

    assert dropped("bodies") == before_bodies + 1


async def test_warning_is_periodic_and_carries_counts_since_last_warning(worker, backlog, caplog, clock):
    await backlog(10_000)

    with caplog.at_level(logging.WARNING):
        await start(worker, new_transaction())  # first drop warns right away
        await start(worker, new_transaction())  # within the interval: silent
        await start(worker, new_transaction())
        assert caplog.text.count("'transactions': ") == 1

        clock.advance(worker.shed_warning_interval)
        await start(worker, new_transaction())

    assert caplog.text.count("'transactions': ") == 2
    assert "'transactions': 3" in caplog.text


async def test_pressure_follows_pushes_while_consumer_is_stalled(worker, backlog):
    await backlog(100)

    before = dropped("bodies")
    await message(worker, new_transaction())

    assert worker.pressure >= 2
    assert dropped("bodies") == before + 1
    assert backlog_gauge(worker) >= 100


async def test_burst_drained_within_the_hold_is_recorded_in_full(worker, backlog, clock):
    await backlog(10_000, held=False)
    clock.advance(1.9)
    before = {kind: dropped(kind) for kind in DROPPED_KINDS}
    transaction = new_transaction()

    await start(worker, transaction)
    await message(worker, transaction)

    assert transaction.markers == set()
    assert {kind: dropped(kind) for kind in DROPPED_KINDS} == before


async def test_a_level_engages_after_two_seconds_at_or_above_it(worker, backlog, clock):
    await backlog(100, held=False)

    clock.advance(1.9)
    assert worker.pressure == 0

    clock.advance(0.1)
    assert worker.pressure == 2


async def test_each_level_engages_once_held_at_or_above_it(worker, backlog, clock):
    await backlog(100, held=False)
    clock.advance(1.5)
    await fill(worker, 900)  # backlog now 1,000 and more

    clock.advance(0.5)
    assert worker.pressure == 2  # 100+ held 2 s, 1,000+ only 0.5 s

    clock.advance(1.5)
    assert worker.pressure == 3


async def test_shedding_stops_as_soon_as_backlog_falls_below_the_level(worker, stall, clock):
    first = await stall()
    await asyncio.sleep(0)
    await fill(worker, 50)
    reached = asyncio.Event()
    await stall(on_start=reached)
    await fill(worker, 60)
    clock.advance(worker.pressure_hold)
    assert worker.pressure == 2

    first.set()
    await reached.wait()  # the consumer ran 50 jobs, 60 are left
    transaction = new_transaction()
    await message(worker, transaction)

    assert transaction.markers == set()


async def test_pressure_and_gauge_return_to_zero_once_drained(worker, stall, clock):
    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)
    assert worker.pressure == 4

    release.set()
    await worker.wait_until_empty()

    assert worker.pressure == 0
    assert backlog_gauge(worker) == 0


def warned_counts(caplog, kind: str) -> int:
    return sum(int(m) for m in re.findall(rf"'{kind}': (\d+)", caplog.text))


async def test_headers_are_not_a_shed_kind():
    assert "headers" not in DROPPED_KINDS
    assert not hasattr(constants, "SHED_HEADERS")


async def test_last_batch_is_reported_at_close(worker, stall, clock, caplog):
    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)
    before = dropped("transactions")

    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            await start(worker, new_transaction())  # one warns right away, four stay pending
        release.set()
        await worker.close()

    assert dropped("transactions") - before == 5
    assert warned_counts(caplog, "transactions") == 5


async def test_last_batch_is_reported_on_idle_tick(worker, backlog, caplog):
    await backlog(10_000)

    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            await start(worker, new_transaction())
        assert warned_counts(caplog, "transactions") == 1

        worker.on_idle()

    assert warned_counts(caplog, "transactions") == 3


async def test_idle_consumer_reports_the_pending_batch(caplog, monkeypatch, clock):
    monkeypatch.setattr(StorageAsyncWorkerQueue, "idle_interval", 0.01)
    worker = StorageAsyncWorkerQueue(MagicMock(), AsyncMock(), AsyncMock())
    worker.clock = clock
    worker._backlog = 10_000
    worker._shed("transactions")
    worker._shed("transactions")
    try:
        with caplog.at_level(logging.WARNING):
            await asyncio.sleep(0.1)
        assert warned_counts(caplog, "transactions") == 2
    finally:
        await worker.close()


async def test_nothing_is_warned_when_nothing_was_dropped(worker, caplog):
    with caplog.at_level(logging.WARNING):
        await start(worker, new_transaction())
        await message(worker, new_transaction())
        worker.on_idle()
        await worker.close()

    assert "under pressure" not in caplog.text


async def test_warned_counts_sum_to_the_counter_increase(worker, stall, caplog, clock):
    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)
    before = {kind: dropped(kind) for kind in DROPPED_KINDS}

    with caplog.at_level(logging.WARNING):
        for i in range(7):
            transaction = new_transaction()
            await start(worker, transaction)
            await message(worker, transaction)
            if i == 3:
                clock.advance(worker.shed_warning_interval)
        release.set()
        await worker.close()

    for kind in DROPPED_KINDS:
        assert warned_counts(caplog, kind) == dropped(kind) - before[kind]
    assert sum(dropped(k) - before[k] for k in DROPPED_KINDS) == 7


async def test_pending_batch_is_reported_by_steady_jobs_once_the_interval_elapsed(worker, stall, clock, caplog):
    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)

    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            await start(worker, new_transaction())  # one warns right away, two stay pending
        release.set()
        await worker.wait_until_empty()
        assert warned_counts(caplog, "transactions") == 1

        # The proxy stays busy: a job every second, never idle, and no further drop.
        async def noop():
            pass

        for _ in range(int(worker.shed_warning_interval)):
            clock.advance(1)
            await worker.push(noop)
            await worker.wait_until_empty()

    assert warned_counts(caplog, "transactions") == 3


async def test_flushed_warning_carries_no_backlog_figure(worker, backlog, caplog):
    await backlog(10_000)

    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            await start(worker, new_transaction())
        worker.on_idle()

    flushed = [r.getMessage() for r in caplog.records if "Storage dropped since last warning" in r.getMessage()]
    assert len(flushed) == 1
    assert "'transactions': 1" in flushed[0]
    assert "backlog" not in flushed[0]


async def test_storage_shutdown_reports_the_pending_batch(worker, stall, clock, caplog):
    from harp_apps.storage.__app__ import on_shutdown

    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)
    storage = AsyncMock()
    provider = MagicMock()
    provider.get.side_effect = lambda t: worker if t is StorageAsyncWorkerQueue else storage

    with caplog.at_level(logging.WARNING):
        for _ in range(4):
            await start(worker, new_transaction())
        assert warned_counts(caplog, "transactions") == 1
        release.set()
        await on_shutdown(MagicMock(provider=provider))

    assert warned_counts(caplog, "transactions") == 4
    storage.finalize.assert_awaited_once()


@pytest.fixture
def recorded(worker):
    """The ``(counts, at)`` calls the worker made to persist its drops."""
    calls = []

    async def record_dropped(batches):
        calls.extend((counts, at) for at, counts in batches.items())

    worker.storage.record_dropped = record_dropped
    return calls


async def settle(worker):
    """Lets the consumer run what the hooks queued."""
    await worker.wait_until_empty()


async def test_drops_are_persisted_as_non_zero_counts_per_kind(worker, stall, clock, recorded):
    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)
    await start(worker, new_transaction())
    await start(worker, new_transaction())
    release.set()
    await settle(worker)

    clock.advance(worker.persist_interval)
    worker.on_idle()
    await settle(worker)

    assert [counts for counts, _ in recorded] == [{"transactions": 2}]


async def test_drops_are_persisted_at_most_once_a_minute(worker, stall, clock, recorded):
    release = await stall()
    await asyncio.sleep(0)
    await fill(worker, 10_000)
    clock.advance(worker.pressure_hold)
    await start(worker, new_transaction())
    release.set()
    await settle(worker)
    worker.on_idle()
    await settle(worker)
    assert len(recorded) == 1  # the first batch goes right away

    worker._shed("transactions")  # the consumer drained: no more pressure, so shed by hand
    clock.advance(worker.persist_interval - 1)
    worker.on_idle()
    await settle(worker)
    assert len(recorded) == 1

    clock.advance(1)
    worker.on_idle()
    await settle(worker)
    assert [counts for counts, _ in recorded] == [{"transactions": 1}, {"transactions": 1}]


async def test_a_busy_proxy_persists_after_the_interval(worker, clock, recorded):
    worker._shed("bodies")
    await fill(worker, 1)
    await settle(worker)
    assert len(recorded) == 1

    worker._shed("bodies")
    clock.advance(worker.persist_interval)
    await fill(worker, 1)
    await settle(worker)

    assert [counts for counts, _ in recorded] == [{"bodies": 1}, {"bodies": 1}]


async def test_nothing_is_persisted_without_drops(worker, clock, recorded):
    await message(worker, new_transaction())
    clock.advance(worker.persist_interval)
    worker.on_idle()
    await fill(worker, 1)
    await settle(worker)
    await worker.flush_dropped()

    assert recorded == []


async def test_flush_persists_the_pending_batch_at_shutdown(worker, clock, recorded):
    worker._shed("messages")
    await fill(worker, 1)
    await settle(worker)
    worker._shed("messages")
    worker._shed("bodies")  # within the interval: waits

    await worker.flush_dropped()

    assert [counts for counts, _ in recorded] == [{"messages": 1}, {"messages": 1, "bodies": 1}]


async def test_persisted_drops_carry_the_wall_time_of_the_drop(worker, clock, recorded):
    with freezegun.freeze_time("2026-12-01 10:59:59", tz_offset=0):
        worker._shed("bodies")
    await worker.flush_dropped()

    assert recorded[0][1] == datetime(2026, 12, 1, 10, 59, 59, tzinfo=UTC)


async def test_kept_drops_are_summed_without_touching_the_counts_given(worker, recorded):
    first, second = {"bodies": 1}, {"bodies": 2, "messages": 1}
    at = datetime(2026, 12, 1, 10, 15, tzinfo=UTC)

    worker._keep_unpersisted(at, first)
    worker._keep_unpersisted(at + timedelta(minutes=5), second)
    await worker.flush_dropped()

    assert recorded == [({"bodies": 3, "messages": 1}, at + timedelta(minutes=5))]
    assert first == {"bodies": 1}
    assert second == {"bodies": 2, "messages": 1}


async def test_a_failed_persist_keeps_the_counts_for_the_next_one(worker, clock):
    outcomes = [RuntimeError("db down"), None]
    seen = []

    async def record_dropped(batches):
        seen.append(list(batches.values()))
        if (outcome := outcomes.pop(0)) is not None:
            raise outcome

    worker.storage.record_dropped = record_dropped
    worker._shed("bodies")
    await worker.flush_dropped()
    worker._shed("bodies")
    await worker.flush_dropped()

    assert seen == [[{"bodies": 1}]] * 3  # the failed batch is retried as it was, the new drop apart


async def test_storage_shutdown_persists_the_pending_batch(worker, clock, recorded):
    from harp_apps.storage.__app__ import on_shutdown

    worker._shed("bodies")
    await fill(worker, 1)
    await settle(worker)
    worker._shed("bodies")
    provider = MagicMock()
    provider.get.side_effect = lambda t: worker if t is StorageAsyncWorkerQueue else AsyncMock()

    await on_shutdown(MagicMock(provider=provider))

    assert [counts for counts, _ in recorded] == [{"bodies": 1}, {"bodies": 1}]


async def test_drops_are_filed_in_the_hour_they_happened(worker, recorded):
    with freezegun.freeze_time("2026-12-01 10:59:30"):
        worker._shed("bodies")
    with freezegun.freeze_time("2026-12-01 11:00:10"):
        worker._shed("bodies")
        worker._shed("messages")

    await worker.flush_dropped()

    assert recorded == [
        ({"bodies": 1}, datetime(2026, 12, 1, 10, 59, 30, tzinfo=UTC)),
        ({"bodies": 1, "messages": 1}, datetime(2026, 12, 1, 11, 0, 10, tzinfo=UTC)),
    ]


async def test_a_failed_persist_keeps_each_hour_apart(worker):
    seen = []

    async def record_dropped(batches):
        seen.append(dict(batches))
        if len(seen) == 1:
            raise RuntimeError("db down")

    worker.storage.record_dropped = record_dropped
    with freezegun.freeze_time("2026-12-01 10:59:30"):
        worker._shed("bodies")
    with freezegun.freeze_time("2026-12-01 11:00:10"):
        worker._shed("bodies")
    await worker.flush_dropped()
    await worker.flush_dropped()

    first, second = datetime(2026, 12, 1, 10, 59, 30, tzinfo=UTC), datetime(2026, 12, 1, 11, 0, 10, tzinfo=UTC)
    assert seen == [{first: {"bodies": 1}}, {first: {"bodies": 1}}, {second: {"bodies": 1}}]  # one write per hour


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_a_write_committed_but_reported_failed_is_not_stalled_nor_counted_twice(sql_storage, caplog):
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, AsyncMock())
    real = sql_storage.record_dropped
    lost_ack = [True]

    async def record_dropped(batches):
        await real(batches)
        if lost_ack:
            lost_ack.pop()
            raise ConnectionError("ack lost")

    sql_storage.record_dropped = record_dropped
    try:
        with freezegun.freeze_time("2026-12-01 10:59:30"):
            worker._shed("bodies")
        await worker.flush_dropped()  # committed, then raised
        with freezegun.freeze_time("2026-12-01 10:59:40"):
            worker._shed("bodies")  # same hour, new drop: a later stamp, no key clash
        with freezegun.freeze_time("2026-12-01 12:00:10"):
            worker._shed("messages")  # a later hour must land
        await worker.flush_dropped()
        await worker.flush_dropped()
    finally:
        await worker.close()

    start = datetime(2026, 12, 1, tzinfo=UTC)
    assert await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=start) == {
        datetime(2026, 12, 1, 10, tzinfo=UTC): {"bodies": 2},
        datetime(2026, 12, 1, 12, tzinfo=UTC): {"messages": 1},
    }


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_a_colliding_hour_is_counted_as_written_and_the_others_land(sql_storage, caplog):
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, AsyncMock())
    stamp = datetime(2026, 12, 1, 10, 59, 30, tzinfo=UTC)
    await sql_storage.record_dropped({stamp: {"bodies": 1}})  # what a lost ack left behind
    try:
        with freezegun.freeze_time(stamp):
            worker._shed("bodies")
        with freezegun.freeze_time("2026-12-01 12:00:10"):
            worker._shed("messages")
        with caplog.at_level(logging.WARNING):
            await worker.flush_dropped()
            await worker.flush_dropped()
    finally:
        await worker.close()

    assert await sql_storage.dropped_by_time_bucket(
        time_bucket="hour", start_datetime=datetime(2026, 12, 1, tzinfo=UTC)
    ) == {
        datetime(2026, 12, 1, 10, tzinfo=UTC): {"bodies": 1},
        datetime(2026, 12, 1, 12, tzinfo=UTC): {"messages": 1},
    }
    assert caplog.text.count("already written") == 1


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_a_long_outage_keeps_few_batches_logs_once_per_attempt_and_loses_nothing(sql_storage, caplog):
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, AsyncMock())
    real = sql_storage.record_dropped
    down = [True]

    async def record_dropped(batches):
        if down:
            raise ConnectionError("db down")
        await real(batches)

    sql_storage.record_dropped = record_dropped
    start = datetime(2026, 12, 1, 8, 0, 0, tzinfo=UTC)
    attempts = 180
    try:
        with caplog.at_level(logging.WARNING):
            for minute in range(attempts):  # three hours, one drop a minute, one write attempt a minute
                with freezegun.freeze_time(start + timedelta(minutes=minute)):
                    worker._shed("bodies")
                await worker.flush_dropped()
                assert len(worker._failed) <= 1
                assert len(worker._unpersisted) <= 4
        assert caplog.text.count("Could not persist the drop counts") == attempts

        down.clear()
        await worker.flush_dropped()
    finally:
        await worker.close()

    result = await sql_storage.dropped_by_time_bucket(time_bucket="hour", start_datetime=start)
    assert sorted(result) == [start + timedelta(hours=h) for h in range(3)]
    assert sum(counts["bodies"] for counts in result.values()) == attempts
    assert worker._failed == {} and worker._unpersisted == {}


async def test_a_values_collision_alone_is_a_lost_ack(worker, caplog):
    async def record_dropped(batches):
        raise ValueError("an integrity error on anything else is a plain failure")

    worker.storage.record_dropped = record_dropped
    worker._shed("bodies")
    await worker.flush_dropped()

    assert len(worker._failed) == 1

    async def collides(batches):
        raise DroppedAlreadyRecorded()

    worker.storage.record_dropped = collides
    await worker.flush_dropped()

    assert worker._failed == {}


def scripted(storage, script):
    """Replaces ``record_dropped`` by one following ``script``: 'ok', 'down' (raises first), 'lost' (writes, then raises)."""
    real = storage.record_dropped

    async def record_dropped(batches):
        mode = script.pop(0) if script else "ok"
        if mode == "down":
            raise ConnectionError("db down")
        await real(batches)
        if mode == "lost":
            raise ConnectionError("ack lost")

    storage.record_dropped = record_dropped


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_a_slow_backlog_does_not_queue_a_second_persist_job_nor_merge_a_batch_that_may_be_written(sql_storage):
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, AsyncMock())
    now = [1000.0]
    worker.clock = lambda: now[0]
    scripted(sql_storage, ["down", "lost", "down"])
    # Only the explicit calls below persist: a hook-queued job would race them for the scripted outcomes.
    worker.after_job = worker.on_idle = lambda: None
    release = asyncio.Event()

    async def stalled():
        await release.wait()

    try:
        await worker.push(stalled)
        await asyncio.sleep(0)
        with freezegun.freeze_time("2026-12-01 10:10:00"):
            worker._shed("bodies")
        worker._schedule_persist()
        now[0] += worker.persist_interval  # the backlog is still stalled a minute later
        with freezegun.freeze_time("2026-12-01 10:20:00"):
            worker._shed("bodies")
        worker._schedule_persist()
        assert worker._queue.qsize() == 1  # a single persist job is waiting behind the stalled one
        release.set()
        await worker.wait_until_empty()
        with freezegun.freeze_time("2026-12-01 10:30:00"):
            worker._shed("bodies")
        await worker.flush_dropped()
        await worker.flush_dropped()
        await worker.flush_dropped()
    finally:
        release.set()
        await worker.close()

    result = await sql_storage.dropped_by_time_bucket(
        time_bucket="hour", start_datetime=datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert sum(sum(counts.values()) for counts in result.values()) == 3


async def test_a_stalled_backlog_queues_one_persist_job_whatever_the_time_passed(worker, clock):
    release = asyncio.Event()

    async def stalled():
        await release.wait()

    async def down(batches):
        raise ConnectionError("db down")

    worker.storage.record_dropped = down
    await worker.push(stalled)
    await asyncio.sleep(0)
    for _ in range(5):
        worker._shed("bodies")
        worker._schedule_persist()
        clock.advance(worker.persist_interval)
    release.set()
    await worker.wait_until_empty()

    assert len(worker._failed) <= 1


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_failed_batches_not_tried_yet_stay_apart_under_their_stamps(sql_storage):
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, AsyncMock())
    first, second = datetime(2026, 12, 1, 10, 10, tzinfo=UTC), datetime(2026, 12, 1, 10, 20, tzinfo=UTC)
    await sql_storage.record_dropped({first: {"bodies": 1}})  # both were written, their answers lost
    await sql_storage.record_dropped({second: {"bodies": 1}})
    worker._failed = {first: {"bodies": 1}, second: {"bodies": 1}}
    scripted(sql_storage, ["down"])
    try:
        with freezegun.freeze_time("2026-12-01 10:30:00"):
            worker._shed("bodies")
        await worker.flush_dropped()  # the first is down again: the second is not tried
        await worker.flush_dropped()
    finally:
        await worker.close()

    result = await sql_storage.dropped_by_time_bucket(
        time_bucket="hour", start_datetime=datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert sum(sum(counts.values()) for counts in result.values()) == 3


@parametrize_with_database_urls("sqlite", "postgresql")
async def test_shutdown_retries_the_batch_of_a_persist_job_failing_in_flight(sql_storage):
    from harp_apps.storage.__app__ import on_shutdown

    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, AsyncMock())
    worker.clock = lambda: 1000.0
    worker._last_persist_at = 0.0  # the interval has elapsed
    real = sql_storage.record_dropped
    outcomes = ["slow failure"]

    async def record_dropped(batches):
        if outcomes:
            outcomes.pop()
            await asyncio.sleep(0.2)
            raise ConnectionError("db down")
        await real(batches)

    sql_storage.record_dropped = record_dropped

    async def last_job():
        await asyncio.sleep(0.01)

    await worker.push(last_job)
    with freezegun.freeze_time("2026-12-01 10:10:00"):
        worker._shed("bodies")
    worker._schedule_persist()  # queued behind the last job, it fails slowly while the shutdown waits
    provider = MagicMock()
    provider.get.side_effect = lambda t: worker if t is StorageAsyncWorkerQueue else AsyncMock()

    await on_shutdown(MagicMock(provider=provider))
    await worker.close()

    result = await sql_storage.dropped_by_time_bucket(
        time_bucket="hour", start_datetime=datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert sum(sum(counts.values()) for counts in result.values()) == 1


async def test_shutdown_returns_when_every_persist_attempt_outlasts_the_interval(worker):
    """A database that answers after longer than the interval must not keep the shutdown queueing attempts."""
    from harp_apps.storage.__app__ import on_shutdown

    worker.persist_interval = 0.3
    worker.clock = asyncio.get_running_loop().time
    attempts = []

    async def record_dropped(batches):
        attempts.append(batches)
        await asyncio.sleep(0.35)
        raise ConnectionError("db down")

    worker.storage.record_dropped = record_dropped
    worker._shed("bodies")
    worker._schedule_persist()
    provider = MagicMock()
    provider.get.side_effect = lambda t: worker if t is StorageAsyncWorkerQueue else AsyncMock()

    async with asyncio.timeout(3):
        await on_shutdown(MagicMock(provider=provider))

    assert len(attempts) == 2  # the pending job, then the shutdown flush
