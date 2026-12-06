import random
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from prometheus_client import REGISTRY
from pydantic import ValidationError
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp.models import Transaction
from harp.utils.guids import generate_transaction_id_ksuid
from harp_apps.proxy.events import (
    EVENT_TRANSACTION_ENDED,
    EVENT_TRANSACTION_MESSAGE,
    EVENT_TRANSACTION_STARTED,
    HttpMessageEvent,
    TransactionEvent,
)
from harp_apps.storage.constants import SKIP_STORAGE
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.settings.sampling import SamplingSettings
from harp_apps.storage.worker import StorageAsyncWorkerQueue


def unsampled() -> float:
    return REGISTRY.get_sample_value("harp_storage_unsampled_total") or 0.0


def dropped_transactions() -> float:
    return REGISTRY.get_sample_value("harp_dropped_total", {"kind": "transactions"}) or 0.0


class TestSamplingSettings:
    def test_defaults_store_everything(self):
        settings = StorageSettings()
        assert settings.sampling.rate == 1
        assert settings.sampling.endpoints == {}

    def test_rate_for_endpoint_overrides_global(self):
        sampling = SamplingSettings(rate=0.5, endpoints={"api": 0.1, "off": 0})
        assert sampling.rate_for("api") == 0.1
        assert sampling.rate_for("off") == 0
        assert sampling.rate_for("other") == 0.5
        assert sampling.rate_for(None) == 0.5

    @pytest.mark.parametrize("rate", [-0.1, 1.1])
    def test_global_rate_out_of_range_is_refused(self, rate):
        with pytest.raises(ValidationError, match=r"sampling\.rate"):
            StorageSettings(sampling={"rate": rate})

    @pytest.mark.parametrize("rate", [-0.1, 1.1])
    def test_endpoint_rate_out_of_range_is_refused(self, rate):
        with pytest.raises(ValidationError, match=r"sampling\.endpoints\.api"):
            StorageSettings(sampling={"endpoints": {"api": rate}})

    @pytest.mark.parametrize("rate", [0, 1])
    def test_bounds_are_accepted(self, rate):
        assert StorageSettings(sampling={"rate": rate}).sampling.rate == rate


def make_worker(sampling: SamplingSettings, seed=0):
    worker = StorageAsyncWorkerQueue(
        MagicMock(), AsyncMock(), AsyncMock(), StorageSettings(sampling=sampling), rng=random.Random(seed)
    )
    worker.dispatcher = AsyncEventDispatcher()
    worker.register_events(worker.dispatcher)
    return worker


def make_transaction(endpoint="api", markers=()):
    transaction = Transaction(
        id=generate_transaction_id_ksuid(),
        type="http",
        endpoint=endpoint,
        started_at=datetime.now(UTC),
    )
    transaction.markers.update(markers)
    return transaction


def make_request_event(transaction):
    request = HttpRequest(method="POST", path="/test", body=b"{}")
    return HttpMessageEvent(transaction, request)


async def run_transaction(worker, transaction):
    """Plays the three events of a transaction and returns the number of storage jobs it queued."""
    worker.push = AsyncMock()
    await worker.dispatcher.adispatch(EVENT_TRANSACTION_STARTED, TransactionEvent(transaction))
    await worker.dispatcher.adispatch(EVENT_TRANSACTION_MESSAGE, make_request_event(transaction))
    transaction.finished_at = datetime.now(UTC)
    await worker.dispatcher.adispatch(EVENT_TRANSACTION_ENDED, TransactionEvent(transaction))
    return worker.push.await_count


class TestSamplingWorker:
    async def test_rate_one_stores(self):
        worker = make_worker(SamplingSettings(rate=1))
        before = unsampled()
        assert await run_transaction(worker, make_transaction()) > 0
        assert unsampled() == before
        await worker.close()

    async def test_rate_zero_stores_nothing_for_the_whole_transaction(self):
        worker = make_worker(SamplingSettings(rate=0))
        before = unsampled()
        assert await run_transaction(worker, make_transaction()) == 0
        assert unsampled() == before + 1
        await worker.close()

    async def test_endpoint_rate_overrides_global(self):
        worker = make_worker(SamplingSettings(rate=1, endpoints={"quiet": 0}))
        assert await run_transaction(worker, make_transaction("quiet")) == 0
        assert await run_transaction(worker, make_transaction("loud")) > 0
        await worker.close()

    async def test_rule_skipped_transaction_is_not_counted_as_unsampled(self):
        worker = make_worker(SamplingSettings(rate=0))
        before = unsampled()
        assert await run_transaction(worker, make_transaction(markers=[SKIP_STORAGE])) == 0
        assert unsampled() == before
        await worker.close()

    async def test_transaction_shed_under_pressure_is_dropped_not_unsampled(self):
        worker = make_worker(SamplingSettings(rate=0))
        worker._held_since[4] = worker.clock() - 100
        before_unsampled, before_dropped = unsampled(), dropped_transactions()
        assert await run_transaction(worker, make_transaction()) == 0
        assert unsampled() == before_unsampled
        assert dropped_transactions() == before_dropped + 1
        await worker.close()

    async def test_skip_storage_rule_still_skips_a_sampled_transaction(self):
        worker = make_worker(SamplingSettings(rate=1))
        before = unsampled()
        assert await run_transaction(worker, make_transaction(markers=[SKIP_STORAGE])) == 0
        assert unsampled() == before
        await worker.close()

    async def test_decision_is_uniform_and_seeded(self):
        worker = make_worker(SamplingSettings(rate=0.3), seed=42)
        expected = random.Random(42)
        for _ in range(50):
            stored = await run_transaction(worker, make_transaction()) > 0
            assert stored == (expected.random() < 0.3)
        await worker.close()

    async def test_a_transaction_is_never_half_stored(self):
        worker = make_worker(SamplingSettings(rate=0.5), seed=1)
        outcomes = set()
        for _ in range(40):
            worker.push = AsyncMock()
            transaction = make_transaction()
            await worker.dispatcher.adispatch(EVENT_TRANSACTION_STARTED, TransactionEvent(transaction))
            started = worker.push.await_count
            await worker.dispatcher.adispatch(EVENT_TRANSACTION_MESSAGE, make_request_event(transaction))
            # the message is queued if and only if the transaction was
            assert (worker.push.await_count > started) == bool(started)
            outcomes.add(bool(started))
        assert outcomes == {True, False}
        await worker.close()


class TestSamplingWiring:
    async def test_configured_rates_reach_the_worker_and_the_overview(self):
        from harp.config import ConfigurationBuilder
        from harp_apps.dashboard.controllers.overview import OverviewController

        system = await ConfigurationBuilder(
            {
                "applications": ["http_client", "storage", "harp_apps.dashboard"],
                "storage": {"sampling": {"rate": 0.25, "endpoints": {"api": 0.5}}},
            },
            use_default_applications=False,
        ).abuild_system(validate_dependencies=False)

        worker = system.provider.get(StorageAsyncWorkerQueue)
        overview = system.provider.get("dashboard.controller.overview")
        assert isinstance(overview, OverviewController)
        for sampling in (worker.sampling, overview.sampling):
            assert sampling.rate == 0.25
            assert sampling.endpoints == {"api": 0.5}
