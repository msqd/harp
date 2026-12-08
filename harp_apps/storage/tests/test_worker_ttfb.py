from datetime import UTC, datetime

from whistle import AsyncEventDispatcher

from harp.models import Transaction
from harp.utils.guids import generate_transaction_id_ksuid
from harp_apps.proxy.events import EVENT_TRANSACTION_ENDED, EVENT_TRANSACTION_STARTED, TransactionEvent
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.types import IBlobStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin
from harp_apps.storage.worker import StorageAsyncWorkerQueue


class TestStorageWorkerTtfb(StorageTestFixtureMixin):
    async def test_time_to_first_byte_is_stored_and_read_back(
        self, sql_storage: SqlStorage, blob_storage: IBlobStorage
    ):
        dispatcher = AsyncEventDispatcher()
        worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, blob_storage)
        worker.register_events(dispatcher)
        transaction = Transaction(
            id=generate_transaction_id_ksuid(), type="http", endpoint="/test", started_at=datetime.now(UTC)
        )
        await dispatcher.adispatch(EVENT_TRANSACTION_STARTED, TransactionEvent(transaction=transaction))
        transaction.finished_at = datetime.now(UTC)
        transaction.elapsed = 4006.0
        transaction.ttfb = 12.5
        await dispatcher.adispatch(EVENT_TRANSACTION_ENDED, TransactionEvent(transaction=transaction))
        await worker.wait_until_empty()

        (stored,) = await sql_storage.get_transaction_list(username="anonymous")

        assert (stored.ttfb, stored.elapsed) == (12.5, 4006.0)
