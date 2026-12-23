import random
from datetime import UTC, datetime
from functools import partial

from prometheus_client import Counter
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine
from whistle import IAsyncEventDispatcher

from harp import get_logger
from harp.http import ClientDisconnected, get_serializer_for
from harp.models import Blob
from harp.models.transactions import encode_cache_flag, encode_markers
from harp.utils.background import AsyncWorkerQueue
from harp_apps.proxy.events import (
    EVENT_TRANSACTION_ENDED,
    EVENT_TRANSACTION_MESSAGE,
    EVENT_TRANSACTION_REMOTE,
    EVENT_TRANSACTION_STARTED,
    HttpMessageEvent,
    TransactionEvent,
)
from harp_apps.storage.constants import (
    CLIENT_DISCONNECTED,
    NO_STORE_REQUEST,
    NO_STORE_RESPONSE,
    SKIP_REQUEST_BODY_STORAGE,
    SKIP_REQUEST_HEADERS_STORAGE,
    SKIP_REQUEST_STORAGE,
    SKIP_RESPONSE_BODY_STORAGE,
    SKIP_RESPONSE_HEADERS_STORAGE,
    SKIP_RESPONSE_STORAGE,
    SHED_BODIES,
    SHED_MESSAGES,
    SKIP_STORAGE,
    TRUNCATED_REQUEST_BODY,
)
from harp_apps.storage.models import Message as SqlMessage
from harp_apps.storage.models import Transaction as SqlTransaction
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.settings.sampling import SamplingSettings
from harp_apps.storage.types import DroppedAlreadyRecorded, IBlobStorage, IStorage

logger = get_logger(__name__)

DROPPED_COUNTER = Counter(
    "harp_dropped",
    "Items the storage worker did not store because of queue pressure, by kind.",
    ["kind"],
)

UNSAMPLED_COUNTER = Counter(
    "harp_storage_unsampled",
    "Transactions the storage worker did not store because the sampling rate left them out.",
)

DROPPED_KINDS = ("transactions", "messages", "bodies")

#: Message kinds that carry the caller's request: its markers (skip, no-store) apply to them alike.
REQUEST_SIDE_KINDS = ("request", "forwarded-request")

#: Backlog size (queued jobs) at which each pressure level starts. A request is about 11 jobs.
PRESSURE_LEVELS = {level: 10**level for level in range(1, 5)}

# Expose every series at 0 from startup, so alerts and rate() never face a missing series.
for _kind in DROPPED_KINDS:
    DROPPED_COUNTER.labels(_kind)


def _cache_control_directives(message) -> set[str]:
    values = message.headers.getall("cache-control", [])
    return {part.split("=")[0].strip().lower() for value in values for part in value.split(",")}


class StorageAsyncWorkerQueue(AsyncWorkerQueue):
    def __init__(
        self,
        engine: AsyncEngine,
        storage: IStorage,
        blob_storage: IBlobStorage,
        settings: StorageSettings = None,
        *,
        rng: random.Random = None,
    ):
        self.sampling = settings.sampling if settings else SamplingSettings()
        self.rng = rng or random.Random()
        self.engine = engine
        self.storage = storage
        self.blob_storage = blob_storage
        self._held_since = dict.fromkeys(PRESSURE_LEVELS)
        super().__init__()
        self.seen = set()
        self._dropped_since_warning = dict.fromkeys(DROPPED_KINDS, 0)
        self._last_shed_warning_at = None
        #: Drops not persisted yet, by UTC hour: ``{hour: (time of the last drop, counts per kind)}``.
        self._unpersisted: dict[datetime, tuple[datetime, dict[str, int]]] = {}
        #: Batches whose write failed, kept as they were stamped: a write that succeeded without telling collides on
        #: its stamp when retried, which tells it was written. New drops never merge into them.
        self._failed: dict[datetime, dict[str, int]] = {}
        self._persist_queued = False
        self._closing = False
        self._last_persist_at = None

    #: Seconds the backlog must stay at or above a pressure level before that level sheds.
    pressure_hold = 2.0

    #: Minimum delay (seconds) between two shedding warnings.
    shed_warning_interval = 10.0

    #: Minimum delay (seconds) between two writes of the drop counts to the metric values.
    persist_interval = 60.0

    #: Seconds without a job after which the drops not warned about yet are reported.
    idle_interval = shed_warning_interval

    def _shed(self, kind: str):
        """Counts a dropped item and, at most once per interval, logs what was dropped since the last warning."""
        DROPPED_COUNTER.labels(kind).inc()
        self._dropped_since_warning[kind] += 1
        self._keep_unpersisted(datetime.now(UTC), {kind: 1})

        now = self.clock()
        if self._last_shed_warning_at is not None and now - self._last_shed_warning_at < self.shed_warning_interval:
            return

        self._warn_shed(now)

    def after_job(self):
        """Reports the pending drops once a warning interval has elapsed, so a proxy that never idles still does."""
        last = self._last_shed_warning_at
        if last is not None and self.clock() - last >= self.shed_warning_interval:
            self.flush_shed_warning()
        self._schedule_persist()

    def on_idle(self):
        """Reports the pending drops: the last batch, which no later drop will trigger."""
        self.flush_shed_warning()
        self._schedule_persist()

    def flush_shed_warning(self):
        """Reports the drops no warning covered yet, without a backlog figure, which is not meaningful once the pressure is gone."""
        if any(self._dropped_since_warning.values()):
            self._warn_shed(self.clock(), flushed=True)

    def _schedule_persist(self):
        """Queues the write of the drops not persisted yet, unless one was queued less than :attr:`persist_interval` ago.

        The job goes straight to the queue, past the shedding: it is the record of what shedding dropped.
        """
        if not (self._unpersisted or self._failed):
            return
        if self._closing or self._persist_queued:
            return  # one at a time: a second job would retry a batch the first one may have written
        now = self.clock()
        if self._last_persist_at is not None and now - self._last_persist_at < self.persist_interval:
            return
        self._last_persist_at = now
        batches = self._take_unpersisted()

        async def persist():
            try:
                await self._persist(batches)
            finally:
                self._persist_queued = False

        self._persist_queued = True
        self._queue.put_nowait((persist, True))

    async def wait_until_persisted(self):
        """For shutdown: waits until the queue is drained and the pending persist job is done, queuing no other.

        A job's last hook may queue a persist job as the queue joins: the join then returns with that job still to run.
        Once closing, no more is queued, so a database slower than the persist interval cannot keep this waiting: what
        the pending job did not write is left to :meth:`flush_dropped`, which tries once.
        """
        self._closing = True
        while True:
            await self.wait_until_empty()
            if not self._persist_queued:
                return

    async def flush_dropped(self):
        """Persists the drops not persisted yet, whatever the interval: for shutdown."""
        if self._unpersisted or self._failed:
            await self._persist(self._take_unpersisted())

    def _keep_unpersisted(self, at: datetime, counts: dict[str, int]):
        """Adds drops to the hour of ``at``. The hour keeps the latest ``at``: the metric value is stamped inside it."""
        hour = at.replace(minute=0, second=0, microsecond=0)
        kept_at, kept = self._unpersisted.get(hour, (at, {}))
        for kind, count in counts.items():
            kept[kind] = kept.get(kind, 0) + count
        self._unpersisted[hour] = (max(kept_at, at), kept)

    def _take_unpersisted(self) -> list[tuple[datetime, dict[str, int], bool]]:
        """The batches to write, the failed ones (flagged) first."""
        batches = [(at, counts, True) for at, counts in self._failed.items()]
        batches += [(at, counts, False) for at, counts in self._unpersisted.values()]
        self._failed = {}
        self._unpersisted = {}
        return batches

    async def _persist(self, batches: list[tuple[datetime, dict[str, int], bool]]):
        """Writes each batch (one hour) in its own transaction, and stops at the first failure.

        The batch that failed may have been written all the same (a lost answer): it is kept under its stamp, so that
        its retry collides, which tells. The ones after it were not tried: those that had failed before stay apart, the
        others go back to their hour, merged with the drops that came since: a long outage keeps one failed batch and one per hour, never one per attempt.
        """
        for index, (at, counts, _) in enumerate(batches):
            try:
                await self.storage.record_dropped({at: counts})
            except DroppedAlreadyRecorded:
                logger.warning("Drop counts already written, skipped", at=at.isoformat(), **counts)
            except Exception as exc:
                logger.exception("Could not persist the drop counts", at=at.isoformat(), error=str(exc))
                self._failed[at] = counts
                for untried_at, untried, was_failed in batches[index + 1 :]:
                    if was_failed:
                        self._failed[untried_at] = untried  # may have been written: kept apart, under its stamp
                    else:
                        self._keep_unpersisted(untried_at, untried)
                return

    def _warn_shed(self, now: float, *, flushed: bool = False):
        counts = dict(self._dropped_since_warning)
        if flushed:
            logger.warning("Storage dropped since last warning", **counts)
        else:
            logger.warning("Storage under pressure, dropped since last warning", backlog=self._backlog, **counts)
        self._dropped_since_warning = dict.fromkeys(DROPPED_KINDS, 0)
        self._last_shed_warning_at = now

    def register_events(self, dispatcher: IAsyncEventDispatcher):
        dispatcher.add_listener(EVENT_TRANSACTION_STARTED, self.on_transaction_started)
        dispatcher.add_listener(EVENT_TRANSACTION_MESSAGE, self.on_transaction_message)
        dispatcher.add_listener(EVENT_TRANSACTION_REMOTE, self.on_transaction_remote)
        dispatcher.add_listener(EVENT_TRANSACTION_ENDED, self.on_transaction_ended)

    def cleanup(self):
        super().cleanup()
        now = self.clock()
        for level, threshold in PRESSURE_LEVELS.items():
            if self._backlog < threshold:
                self._held_since[level] = None
            elif self._held_since[level] is None:
                self._held_since[level] = now

    @property
    def pressure(self) -> int:
        """Highest level whose backlog threshold has been held for :attr:`pressure_hold` seconds, else 0.

        At 2, bodies are shed; at 3, messages; at 4, whole transactions. A shorter burst sheds nothing.
        """
        now = self.clock()
        held = (
            level
            for level, since in self._held_since.items()
            if since is not None and now - since >= self.pressure_hold
        )
        return max(held, default=0)

    async def on_transaction_started(self, event: TransactionEvent):
        """Event handler to store the transaction in the database."""

        if self.pressure >= 4:
            event.transaction.markers.add(SKIP_STORAGE)
            self._shed("transactions")

        if SKIP_STORAGE not in event.transaction.markers and not self._is_sampled(event):
            # Decided once, here: the marker makes the message and end handlers skip the whole transaction too.
            event.transaction.markers.add(SKIP_STORAGE)
            UNSAMPLED_COUNTER.inc()

        if SKIP_STORAGE in event.transaction.markers:
            return

        # Copy fields into a dict that won't change before the task is handled
        transaction_data = event.transaction.as_storable_dict(with_tags=True)

        async def create_transaction():
            return await self.storage.transactions.create(transaction_data)

        # Schedule
        await self.push(create_transaction)

    def _is_sampled(self, event: TransactionEvent) -> bool:
        return self.rng.random() < self.sampling.rate_for(event.transaction.endpoint)

    @staticmethod
    def _mark_no_store(event: HttpMessageEvent):
        """ADR-0002: a caller's ``no-store`` suppresses both payloads, an origin's only its own response."""
        markers = event.transaction.markers
        if "no-store" not in _cache_control_directives(event.message):
            return
        if event.message.kind in REQUEST_SIDE_KINDS:
            markers.update((NO_STORE_REQUEST, NO_STORE_RESPONSE))
        elif event.message.kind == "response":
            markers.add(NO_STORE_RESPONSE)

    @staticmethod
    def _is_no_store(event: HttpMessageEvent) -> bool:
        wanted = NO_STORE_REQUEST if event.message.kind in REQUEST_SIDE_KINDS else NO_STORE_RESPONSE
        return wanted in event.transaction.markers

    async def on_transaction_message(self, event: HttpMessageEvent):
        if SKIP_STORAGE in event.transaction.markers:
            return

        self._mark_no_store(event)

        if self.pressure >= 3:
            event.transaction.markers.add(SHED_MESSAGES)
            self._shed("messages")
            return

        # Check if we should skip this entire message
        skip_message = (
            event.message.kind in REQUEST_SIDE_KINDS
            and SKIP_REQUEST_STORAGE in event.transaction.markers
            or event.message.kind == "response"
            and SKIP_RESPONSE_STORAGE in event.transaction.markers
        )
        if skip_message:
            logger.debug(
                "Skipping storing message",
                kind=event.message.kind,
                transaction_id=event.transaction.id,
            )
            return

        try:
            await event.message.aread()
        except ClientDisconnected:
            # The client left mid-body: record what arrived. The proxy ends the transaction on its own.
            event.transaction.markers.add(CLIENT_DISCONNECTED)
        serializer = get_serializer_for(event.message, event.transaction.redaction)

        message_data = {
            "transaction_id": event.transaction.id,
            "kind": event.message.kind,
            "summary": serializer.summary,
            "created_at": event.message.created_at,
        }

        # Check if we should skip headers
        skip_headers = (
            event.message.kind in REQUEST_SIDE_KINDS
            and SKIP_REQUEST_HEADERS_STORAGE in event.transaction.markers
            or event.message.kind == "response"
            and SKIP_RESPONSE_HEADERS_STORAGE in event.transaction.markers
        ) or self._is_no_store(event)

        # Eventually store the headers blob (later)
        if not skip_headers:
            headers_blob = await Blob.afrom_data(serializer.headers, content_type="http/headers")
            await self.push(partial(self.blob_storage.put, headers_blob), ignore_errors=True)
            message_data["headers"] = headers_blob.id
        else:
            logger.debug(
                "Skipping storing headers",
                kind=event.message.kind,
                transaction_id=event.transaction.id,
                summary=serializer.summary,
            )

        # Check if we should skip body
        skip_body = (
            event.message.kind == "forwarded-request"
            or event.message.kind == "request"
            and SKIP_REQUEST_BODY_STORAGE in event.transaction.markers
            or event.message.kind == "response"
            and SKIP_RESPONSE_BODY_STORAGE in event.transaction.markers
        ) or self._is_no_store(event)

        # Eventually store the content blob (later)
        if not skip_body and self.pressure <= 1:
            body = serializer.body
            if event.max_body_size is not None and len(body) > event.max_body_size:
                body = body[: event.max_body_size]
                event.transaction.markers.add(TRUNCATED_REQUEST_BODY)
            content_type = event.message.headers.getall("content-type", [None])[0]
            content_blob = await Blob.afrom_data(body, content_type=content_type)
            await self.push(partial(self.blob_storage.put, content_blob), ignore_errors=True)
            message_data["body"] = content_blob.id
        elif not skip_body:
            event.transaction.markers.add(SHED_BODIES)
            self._shed("bodies")
        else:
            logger.debug(
                "Skipping storing body",
                kind=event.message.kind,
                transaction_id=event.transaction.id,
                summary=serializer.summary,
            )

        async def create_message():
            async with self.engine.connect() as conn:
                await conn.execute(insert(SqlMessage).values(**message_data))
                await conn.commit()

        await self.push(create_message)

    async def on_transaction_remote(self, event: TransactionEvent):
        """Record the remote as soon as it is chosen, so in-progress transactions already match a remote filter.

        The worker is a single FIFO consumer: this update always runs after the insert of the transaction."""
        if SKIP_STORAGE in event.transaction.markers:
            return

        transaction_id = event.transaction.id
        remote = event.transaction.extras.get("remote")

        async def update_remote():
            async with self.engine.connect() as conn:
                await conn.execute(
                    update(SqlTransaction).where(SqlTransaction.id == transaction_id).values(x_remote=remote)
                )
                await conn.commit()

        await self.push(update_remote)

    async def on_transaction_ended(self, event: TransactionEvent):
        if SKIP_STORAGE in event.transaction.markers:
            return

        transaction_id = event.transaction.id

        transaction_data = {
            "finished_at": event.transaction.finished_at.astimezone(UTC),
            "elapsed": event.transaction.elapsed,
            "ttfb": event.transaction.ttfb,
            "tpdex": event.transaction.tpdex,
            "x_remote": event.transaction.extras.get("remote"),
            "x_status_class": event.transaction.extras.get("status_class"),
            "x_cached": encode_cache_flag(event.transaction.extras.get("cached")),
            "markers": encode_markers(event.transaction.markers),
        }

        async def update_transaction():
            async with self.engine.connect() as conn:
                await conn.execute(
                    update(SqlTransaction)
                    .where(
                        SqlTransaction.id == transaction_id,
                    )
                    .values(**transaction_data)
                )
                await conn.commit()

        await self.push(update_transaction)
