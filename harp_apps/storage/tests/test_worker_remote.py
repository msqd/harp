from datetime import UTC, datetime, timedelta

from whistle import AsyncEventDispatcher

from harp.models import Transaction
from harp.utils.guids import generate_transaction_id_ksuid
from harp_apps.storage.constants import SKIP_STORAGE
from harp_apps.proxy.events import EVENT_TRANSACTION_REMOTE, EVENT_TRANSACTION_STARTED, TransactionEvent
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.types import IBlobStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin
from harp_apps.storage.worker import StorageAsyncWorkerQueue


class TestStorageWorkerRemote(StorageTestFixtureMixin):
    async def test_remote_is_stored_as_soon_as_chosen_so_in_progress_transactions_match_the_filter(
        self, sql_storage: SqlStorage, blob_storage: IBlobStorage
    ):
        dispatcher = AsyncEventDispatcher()
        worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, blob_storage)
        worker.register_events(dispatcher)
        now = datetime.now(UTC)
        transaction = Transaction(id=generate_transaction_id_ksuid(), type="http", endpoint="/test", started_at=now)

        await dispatcher.adispatch(EVENT_TRANSACTION_STARTED, TransactionEvent(transaction=transaction))
        transaction.extras["remote"] = "http://a.example/"
        await dispatcher.adispatch(EVENT_TRANSACTION_REMOTE, TransactionEvent(transaction=transaction))
        await worker.wait_until_empty()

        listed = await sql_storage.get_transaction_list(
            username="anonymous", filters={"remote": ["http://a.example/"]}, now=now + timedelta(seconds=1)
        )

        assert listed.meta["in_progress"] == 1

    async def test_nothing_is_queued_for_a_transaction_that_is_not_stored(
        self, sql_storage: SqlStorage, blob_storage: IBlobStorage
    ):
        worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, blob_storage)
        transaction = Transaction(
            id=generate_transaction_id_ksuid(),
            type="http",
            endpoint="/test",
            started_at=datetime.now(UTC),
            markers={SKIP_STORAGE},
            extras={"remote": "http://a.example/"},
        )

        await worker.on_transaction_remote(TransactionEvent(transaction=transaction))

        assert worker._queue.empty()
