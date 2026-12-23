from datetime import datetime
from typing import Iterable, Protocol

from harp_apps.storage.types import TransactionsGroupedByTimeBucket


class InvalidCursor(Exception):
    """The pagination cursor cannot be an id of this storage."""


class DroppedAlreadyRecorded(Exception):
    """A drop batch to persist collides with a stored one: an earlier attempt wrote it."""


class IStorage(Protocol):
    async def initialize(self):
        """Coroutine function to initialize the instance."""
        ...

    async def finalize(self):
        """Coroutine function to finalize the instance. Should release resources, close files etc... The caller should
        make sure to call finalize on all cases where the instance is not needed anymore to get a clean shutdown.
        """
        ...

    async def get_transaction_list(
        self,
        *,
        username: str,
        with_messages=False,
        filters=None,
        page: int = 1,
        cursor: str = "",
        text_search: str = "",
        from_: datetime | None = None,
        to: datetime | None = None,
        now: datetime | None = None,
    ):
        """Find transactions, newest first, using optional filters, for example to be displayed in the dashboard.
        ``from_`` (included) and ``to`` (excluded) bound the start time. Transactions in progress at ``now`` (unfinished
        and younger than 5 minutes) are not listed: ``meta["in_progress"]`` counts them under the same filters, search
        and period, whatever the cursor. Older unfinished ones are listed, marked ``abandoned``."""
        ...

    async def get_transaction(
        self,
        id: str,
        *,
        username: str,
        now: datetime | None = None,
    ):
        """Find a transaction, by id. An unfinished one older than 5 minutes at ``now`` is marked ``abandoned``."""
        ...

    async def get_facet_counts(
        self,
        *,
        username: str,
        text_search: str = "",
        from_: datetime | None = None,
        to: datetime | None = None,
        now: datetime | None = None,
    ) -> dict[str, dict[str, int] | dict[str, dict[str, int]]]:
        """Transaction counts per value for the ``endpoint``, ``method``, ``status`` and ``flag`` facets (flags of
        ``username``) as ``{facet: {value: count}}``, and under ``tags`` ``{key: {value: count}}``: per tag key its 20
        most frequent values, most frequent first, over
        the transactions matching ``text_search`` and started in ``[from_, to)``, those in progress at ``now`` left out
        as in the list. Facets do not narrow each other. Never
        cached: the counts belong to one query."""
        ...

    async def transactions_grouped_by_time_bucket(
        self, *, endpoint: str | None, time_bucket: str, start_datetime: datetime
    ) -> list[TransactionsGroupedByTimeBucket]: ...

    async def record_dropped(self, batches: dict[datetime, dict[str, int]]):
        """Persists what the storage worker dropped under pressure, as ``storage.dropped.<kind>`` metric values stamped
        with the key of each batch (counts per kind), in one transaction: all of it or none."""
        ...

    async def dropped_by_time_bucket(
        self, *, time_bucket: str, start_datetime: datetime | None
    ) -> dict[datetime, dict[str, int]]:
        """Persisted drop counts per kind, for each time bucket holding any, from ``start_datetime`` on."""
        ...

    async def set_user_flag(self, *, transaction_id: str, username: str, flag: int, value=True):
        """Sets or unsets a user flag on a transaction."""
        ...

    async def create_users_once_ready(self, users: Iterable[str]):
        """Create users."""
        ...

    async def get_usage(self):
        """Get storage usage."""
        ...
