import asyncio
import sqlite3
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from operator import itemgetter
from typing import Iterable, Optional, override

from sqlalchemy import String, and_, case, cast, delete, false, func, literal, or_, select, text, union_all
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError, NoResultFound
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlalchemy.sql.functions import count

from harp import get_logger
from harp.models import Results, Transaction
from harp.settings import PAGE_SIZE
from harp.utils.dates import ensure_datetime
from harp_apps.storage.constants import ABANDONED, DROPPED_METRIC_PREFIX, IN_PROGRESS_MAX_AGE, TimeBucket
from harp_apps.storage.utils.sql import is_valid_identifier, valid_identifiers, without_nul
from harp_apps.storage.models import (
    FLAGS_BY_NAME,
    FLAGS_BY_TYPE,
    Base,
    BlobsRepository,
    FlagsRepository,
)
from harp_apps.storage.models import Message as SqlMessage
from harp_apps.storage.models import (
    MessagesRepository,
    Metric as SqlMetric,
    MetricsRepository,
    MetricValue,
    MetricValuesRepository,
    TagsRepository,
    TagValuesRepository,
)
from harp_apps.storage.models import Tag as SqlTag
from harp_apps.storage.models import TagValue as SqlTagValue
from harp_apps.storage.models import Transaction as SqlTransaction
from harp_apps.storage.models import (
    TransactionsRepository,
)
from harp_apps.storage.models.transactions import transaction_tag_values_association_table
from harp_apps.storage.models import User as SqlUser
from harp_apps.storage.models import UserFlag as SqlUserFlag
from harp_apps.storage.models import (
    UsersRepository,
)
from harp_apps.storage.settings import StorageSettings
from harp_apps.storage.types import (
    DroppedAlreadyRecorded,
    IBlobStorage,
    InvalidCursor,
    IStorage,
    TransactionsGroupedByTimeBucket,
)
from harp_apps.storage.utils.dates import TruncDatetime

logger = get_logger(__name__)

_FILTER_COLUMN_NAMES = {
    "method": "x_method",
    "status": "x_status_class",
    "remote": "x_remote",
    "tpdex": "tpdex",
}


def _numerical_filter_query(query, name: str, values: dict[str, float]):
    if values:
        column_name = _FILTER_COLUMN_NAMES.get(name, name)
        column = getattr(SqlTransaction, column_name)

        min_val = values.get("min")
        max_val = values.get("max")

        if min_val is not None and max_val is not None:
            query = query.filter(column.between(min_val, max_val))
        elif min_val is not None:
            query = query.filter(column >= min_val)
        elif max_val is not None:
            query = query.filter(column <= max_val)

    return query


def _filter_query(query, name, values):
    if values:
        query = query.filter(
            getattr(
                SqlTransaction,
                _FILTER_COLUMN_NAMES.get(name, name),
            ).in_(valid_identifiers(values))
        )
    return query


def _filter_query_for_user_flags(query, values, /, *, user_id, dialect):
    """
    Keep transactions the user flagged with any of ``values``; ``"NULL"`` also keeps those the user did not flag at all.
    Flags are tested with subqueries, not joined, so a transaction is one row for the count and the page, and another
    user's flags are never looked at. Flags alone are looked up by ``IN``, which lets the database start from them (few
    per user). With ``"NULL"``, almost every transaction is a candidate: each is looked up in the user's flags, see
    :func:`_is_flagged`.
    """
    if values:
        types = [FLAGS_BY_NAME[value] for value in values if value in FLAGS_BY_NAME]
        if "NULL" not in values:
            return query.filter(SqlTransaction.id.in_(_flagged_ids(user_id, SqlUserFlag.type.in_(types))))
        if types:
            # flagged with another type first: rare, so the selected flags, maybe many, are seldom read
            query = query.filter(
                or_(
                    ~_is_flagged(user_id, SqlUserFlag.type.not_in(types), dialect=dialect),
                    _is_flagged(user_id, SqlUserFlag.type.in_(types), dialect=dialect),
                )
            )
        else:
            query = query.filter(~_is_flagged(user_id, dialect=dialect))
    return query


def _flagged_ids(user_id, *criteria):
    return select(SqlUserFlag.transaction_id).where(SqlUserFlag.user_id == user_id, *criteria)


def _is_flagged(user_id, *criteria, dialect):
    """
    Whether the user has a flag matching ``criteria`` on the transaction, at a cost that never multiplies transactions by
    flags.
    """
    flagged_ids = _flagged_ids(user_id, *criteria)
    if dialect == "postgresql":
        # unnest(ARRAY(...)) looks useless, but keeps PostgreSQL from comparing every transaction with every flag. It
        # hashes a subquery only if it expects the result to fit in work_mem, from statistics that may be outdated. It
        # does not look inside an array: it expects a few rows, so it always hashes, whatever the number of flags.
        flagged_ids = select(func.unnest(func.array(flagged_ids.scalar_subquery())))
        return SqlTransaction.id.in_(flagged_ids)
    return flagged_ids.where(SqlUserFlag.transaction_id == SqlTransaction.id).exists()


TAG_FACET_MAX_VALUES = 20
"""Values listed per tag key in the tags facet, the most frequent first."""


def _filter_tags(query, tags: Optional[dict[str, list[str]]]):
    """
    Keep transactions carrying, for every key of ``tags``, any of its values. Each key is an ``EXISTS`` over the
    association (primary key ``(transaction_id, value_id)``) joined to the unique ``(tag_id, value)`` and ``tags.name``
    rows, so a transaction stays one row and no index is needed. A key or value holding a NUL byte can match no stored
    tag: the value is dropped, and a key left with no value matches nothing, it never widens the filter.
    """
    for key, values in (tags or {}).items():
        values = valid_identifiers(values) if is_valid_identifier(key) else []
        if not values:
            return query.filter(false())
        query = query.filter(
            select(literal(1))
            .select_from(transaction_tag_values_association_table)
            .join(SqlTagValue, SqlTagValue.id == transaction_tag_values_association_table.c.value_id)
            .join(SqlTag, SqlTag.id == SqlTagValue.tag_id)
            .where(
                transaction_tag_values_association_table.c.transaction_id == SqlTransaction.id,
                SqlTag.name == key,
                SqlTagValue.value.in_(values),
            )
            .exists()
        )
    return query


def _period_clauses(from_: Optional[datetime], to: Optional[datetime]) -> list:
    """Conditions keeping transactions started in ``[from_, to)``, either bound optional, naive values being UTC."""
    clauses = []
    if from_ is not None:
        clauses.append(SqlTransaction.started_at >= ensure_datetime(from_, UTC))
    if to is not None:
        clauses.append(SqlTransaction.started_at < ensure_datetime(to, UTC))
    return clauses


def _in_progress_clause(now: datetime):
    """Condition keeping transactions in progress at ``now``: unfinished and younger than ``IN_PROGRESS_MAX_AGE``."""
    return and_(
        SqlTransaction.finished_at.is_(None),
        SqlTransaction.started_at > ensure_datetime(now, UTC) - IN_PROGRESS_MAX_AGE,
    )


def _mark_abandoned(transaction: Transaction, now: datetime) -> Transaction:
    """Add the ``abandoned`` marker (never stored) to a transaction unfinished for at least ``IN_PROGRESS_MAX_AGE``."""
    if transaction.finished_at is None and transaction.started_at <= ensure_datetime(now, UTC) - IN_PROGRESS_MAX_AGE:
        transaction.markers.add(ABANDONED)
    return transaction


def _filter_period(query, from_: Optional[datetime], to: Optional[datetime]):
    return query.filter(*_period_clauses(from_, to))


def _text_clause(search_text: str):
    """
    Condition keeping transactions whose endpoint or any message summary contains ``search_text``, matched literally
    (``%`` and ``_`` are not wildcards). Messages are tested with ``EXISTS``, not joined, so a transaction is one row
    however many messages match, and the count and the page apply to transactions. NUL bytes are dropped: PostgreSQL
    refuses them in text.
    """
    search_text = without_nul(search_text)
    message_matches = (
        select(SqlMessage.id)
        .where(
            SqlMessage.transaction_id == SqlTransaction.id, SqlMessage.summary.icontains(search_text, autoescape=True)
        )
        .exists()
    )
    return SqlTransaction.endpoint.icontains(search_text, autoescape=True) | message_matches


def _filter_transactions_based_on_text(query, search_text: str):
    return query.filter(_text_clause(search_text))


def _in_scope(text_search: str, from_: Optional[datetime], to: Optional[datetime], now: Optional[datetime] = None):
    """The CTE of the transactions the list shows before its facet filters: the scope of every facet count."""
    scope = [*_period_clauses(from_, to), ~_in_progress_clause(now or datetime.now(UTC))]
    if text_search:
        scope.append(_text_clause(text_search))

    in_scope = (
        select(SqlTransaction.id, SqlTransaction.endpoint, SqlTransaction.x_method, SqlTransaction.x_status_class)
        .where(*scope)
        .cte("in_scope")
    )
    if not text_search:
        # without search, the period alone is cheaper re-read from its index per facet than materialized
        in_scope = in_scope.prefix_with("NOT MATERIALIZED", dialect="postgresql")
    elif sqlite3.sqlite_version_info >= (3, 35):
        # SQLite inlines a CTE into each UNION ALL branch unless told otherwise (keyword since 3.35.0)
        in_scope = in_scope.prefix_with("MATERIALIZED", dialect="sqlite")
    return in_scope


def _facet_counts_statement(
    user_id, text_search: str, from_: Optional[datetime], to: Optional[datetime], now: Optional[datetime] = None
):
    """The single ``UNION ALL`` statement behind :meth:`SqlStorage.get_facet_counts` (pure, nothing is executed)."""
    in_scope = _in_scope(text_search, from_, to, now)
    flags = and_(SqlUserFlag.transaction_id == in_scope.c.id, SqlUserFlag.user_id == user_id)
    grouped = union_all(
        *(
            select(literal(name), cast(column, String), func.count()).group_by(column)
            for name, column in (
                ("endpoint", in_scope.c.endpoint),
                ("method", in_scope.c.x_method),
                ("status", in_scope.c.x_status_class),
            )
        ),
        select(literal("flag"), cast(SqlUserFlag.type, String), func.count())
        .select_from(in_scope.outerjoin(SqlUserFlag, flags))
        .group_by(SqlUserFlag.type),
    )
    return grouped


def _tag_counts_statement(
    text_search: str, from_: Optional[datetime], to: Optional[datetime], now: Optional[datetime] = None
):
    """
    Counts of the scope per tag key and value, the :data:`TAG_FACET_MAX_VALUES` most frequent per key (ties by value).
    Ranked in SQL (``row_number`` per key), so a key with many values never ships them all.
    """
    in_scope = _in_scope(text_search, from_, to, now)
    association = transaction_tag_values_association_table
    counted = (
        select(SqlTag.name.label("key"), SqlTagValue.value.label("value"), func.count().label("total"))
        .select_from(in_scope)
        .join(association, association.c.transaction_id == in_scope.c.id)
        .join(SqlTagValue, SqlTagValue.id == association.c.value_id)
        .join(SqlTag, SqlTag.id == SqlTagValue.tag_id)
        .group_by(SqlTag.name, SqlTagValue.value)
        .subquery("counted")
    )
    ranked = select(
        counted,
        func.row_number()
        .over(partition_by=counted.c.key, order_by=(counted.c.total.desc(), counted.c.value))
        .label("rank"),
    ).subquery("ranked")
    return (
        select(ranked.c.key, ranked.c.value, ranked.c.total)
        .where(ranked.c.rank <= TAG_FACET_MAX_VALUES)
        .order_by(ranked.c.key, ranked.c.rank)
    )


class SqlStorage(IStorage):
    """
    Storage implementation using SQLAlchemy (async).

    Currently supported/tested database drivers:

    - asyncpg (postgresql+asyncpg://...)

    And also, for development/testing purposes:

    - aiosqlite (sqlite+aiosqlite://...)

    Other async postgresql drivers may work, but as they're not included in the test suite, you may have surprises.
    Contributions welcome.

    """

    engine: AsyncEngine
    """Reference to the sqlalchemy async engine, which is a gateway to the database connectivity, able to provide a
    connection used to execute queries."""

    def __init__(self, engine: AsyncEngine, blob_storage: IBlobStorage, settings: StorageSettings):
        self.metadata = Base.metadata

        self.blob_storage = blob_storage

        self.engine = engine
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

        self._is_ready = asyncio.Event()
        self._is_finalized = False
        self._user_tasks: set[asyncio.Task] = set()

        self.blobs = BlobsRepository(self.session_factory)
        self.messages = MessagesRepository(self.session_factory)
        self.tags = TagsRepository(self.session_factory)
        self.tag_values = TagValuesRepository(self.session_factory)
        self.transactions = TransactionsRepository(self.session_factory, tags=self.tags, tag_values=self.tag_values)
        self.users = UsersRepository(self.session_factory)
        self.metrics = MetricsRepository(self.session_factory)
        self.metric_values = MetricValuesRepository(self.session_factory)
        self.flags = FlagsRepository(self.session_factory)

    def __repr__(self):
        return f'<{type(self).__name__} dialect="{self.engine.dialect.name}" object at {hex(id(self))}>'

    @asynccontextmanager
    async def begin(self):
        async with self.session_factory() as session:
            async with session.begin():
                yield session

    def install_debugging_instrumentation(self, *, echo=False):
        self._original_session_factory = self.session_factory
        self._debug_index = 1
        self.sql_queries = []

        if echo:
            from rich.console import Console
            from rich.syntax import Syntax

            _console = Console(force_terminal=True, width=180)

        @asynccontextmanager
        async def _session_factory():
            async with self._original_session_factory() as session:
                original_execute = session.sync_session._execute_internal

                def _instrumented_execute(statement, *args, **kwargs):
                    sql_query = str(
                        statement.compile(
                            session.sync_session.bind,
                            compile_kwargs={"literal_binds": True},
                        )
                    )
                    self.sql_queries.append(sql_query)

                    final_result = original_execute(statement, *args, **kwargs)

                    if echo:
                        _console.print(f"🛢 SQL QUERY (#{self._debug_index})", style="bold")
                        _console.print(
                            Syntax(
                                sql_query,
                                "sql",
                                word_wrap=True,
                                theme="vs",
                            )
                        )

                    if echo and self.engine.dialect.name == "postgresql":
                        _get0 = itemgetter(0)
                        _console.print(f"🛢 EXPLAIN ANALYZE (#{self._debug_index})", style="bold")
                        _console.print(
                            Syntax(
                                "\n".join(
                                    map(
                                        _get0,
                                        original_execute(text("EXPLAIN ANALYZE " + sql_query)).fetchall(),
                                    )
                                ),
                                "sql",
                                word_wrap=True,
                                theme="vs",
                            )
                        )

                    self._debug_index += 1
                    return final_result

                session.sync_session._execute_internal = _instrumented_execute
                try:
                    yield session
                finally:
                    session.sync_session._execute_internal = original_execute

        self.session_factory = _session_factory

    async def initialize(self):
        """Initialize database."""
        await self.create_users(["anonymous"])
        self._is_ready.set()

    async def finalize(self):
        self._is_finalized = True
        if self._user_tasks:
            # A storage that never got ready will not get ready anymore: waiting would hang.
            if not self._is_ready.is_set():
                for task in self._user_tasks:
                    task.cancel()
            await asyncio.wait(self._user_tasks)
        await self.engine.dispose()

    @override
    async def get_facet_counts(
        self,
        *,
        username: str,
        text_search: str = "",
        from_: Optional[datetime] = None,
        to: Optional[datetime] = None,
        now: Optional[datetime] = None,
    ) -> dict[str, dict[str, int] | dict[str, dict[str, int]]]:
        """
        Implements :meth:`IStorage.get_facet_counts`. The scope (period and search) is evaluated once, as a CTE of the
        matching transactions, and one statement groups it per facet (``UNION ALL``); facets do not narrow each other.
        With a search, the CTE is materialized: PostgreSQL does it by default, SQLite only when told (``MATERIALIZED``,
        SQLite >= 3.35.0; older versions inline it and run the search once per facet). Without search, PostgreSQL
        re-reads the period from the ``started_at`` index per facet instead, and SQLite inlines the CTE the same way.

        - endpoint: the scope grouped by endpoint, zero-filled from ``SELECT DISTINCT endpoint`` (indexed), so endpoints
          with no match in scope are still listed, with 0.
        - method, status: the scope grouped by ``x_method`` / ``x_status_class``.
        - flag: the scope left-joined to the user's flags on ``transaction_id``, grouped by flag type; no flag is
          ``NULL``.
        - tags: per tag key, the :data:`TAG_FACET_MAX_VALUES` most frequent values over the same scope (a second
          statement, as the ranking cannot sit in the ``UNION ALL``), most frequent first.
        """
        user = await self.users.find_one_by_username(username)
        grouped = _facet_counts_statement(user.id if user else None, text_search, from_, to, now)

        async with self.begin() as session:
            endpoints = (await session.scalars(select(SqlTransaction.endpoint).distinct())).all()
            rows = (await session.execute(grouped)).all()
            tag_rows = (await session.execute(_tag_counts_statement(text_search, from_, to, now))).all()

        counts = {
            "endpoint": dict.fromkeys((e for e in endpoints if e is not None), 0),
            "method": {},
            "status": {},
            "flag": {},
            "tags": {},
        }
        for key, value, total in tag_rows:
            counts["tags"].setdefault(key, {})[value] = int(total)
        for name, key, total in rows:
            if name == "flag":
                key = "NULL" if key is None else FLAGS_BY_TYPE.get(int(key))
            if key is not None:
                counts[name][key] = int(total)
        return counts

    @override
    async def get_transaction_list(
        self,
        *,
        username: str,
        with_messages=False,
        filters=None,
        page: int = 1,
        cursor: str = "",
        text_search="",
        from_: Optional[datetime] = None,
        to: Optional[datetime] = None,
        now: Optional[datetime] = None,
    ):
        """
        Implements :meth:`Storage.find_transactions <harp.typedefs.storage.Storage.find_transactions>`.

        Transactions are listed newest first. ``from_`` (included) and ``to`` (excluded) bound ``started_at``, naive
        values being UTC; the text search is applied together with that bound.

        Transactions in progress at ``now`` (default: the current time) are left out of the list and of ``total``, and
        counted in ``meta["in_progress"]`` under the same filters, search and period, whatever the cursor. Unfinished
        transactions older than :data:`IN_PROGRESS_MAX_AGE` are listed, with the ``abandoned`` marker.
        """
        now = now or datetime.now(UTC)

        user = await self.users.find_one_by_username(username)

        result = Results()
        query = self.transactions.select(
            with_messages=with_messages,
            with_user_flags=user.id if user else False,
            with_tags=True,
        )

        if filters:
            query = _filter_query(query, "endpoint", filters.get("endpoint", None))
            query = _filter_query(query, "method", filters.get("method", None))
            query = _filter_query(query, "status", filters.get("status", None))
            query = _filter_query(query, "remote", filters.get("remote", None))
            query = _filter_query_for_user_flags(
                query, filters.get("flag", None), user_id=user.id, dialect=self.engine.dialect.name
            )
            query = _numerical_filter_query(query, "tpdex", filters.get("tpdex", None))
            query = _filter_tags(query, filters.get("tag", None))

        query = _filter_period(query, from_, to)

        if text_search:
            query = _filter_transactions_based_on_text(query, text_search)

        in_progress = _in_progress_clause(now)

        # ids are time-ordered ksuids: order and cursor compare them bytewise (sqlite already does), whatever
        # collation the database column has
        byte_ordered_id = (
            SqlTransaction.id.collate("C") if self.engine.dialect.name == "postgresql" else SqlTransaction.id
        )
        query = query.order_by(SqlTransaction.started_at.desc(), byte_ordered_id.desc())

        # the cursor bounds the page and its total, not the count of transactions in progress
        listed = ~in_progress
        if page and cursor:
            if not is_valid_identifier(cursor):
                raise InvalidCursor("Invalid 'cursor'")
            listed = and_(listed, byte_ordered_id <= cursor)

        async with self.begin() as session:
            # count items from query
            # (transactions in progress are left out of the total and counted apart, in the same statement, whatever the cursor)
            result.meta["total"], result.meta["in_progress"] = (
                await session.execute(
                    query.with_only_columns(
                        func.count(SqlTransaction.id).filter(listed),
                        func.count(SqlTransaction.id).filter(in_progress),
                    ).order_by(None)
                )
            ).one()
            query = query.filter(listed)

            # apply limit/offset (after count), then read the page in the same session so count and
            # list share one transaction (one round-trip setup, consistent snapshot).
            query = query.limit(PAGE_SIZE)
            if page:
                query = query.offset(max(0, (page - 1) * PAGE_SIZE))

            for transaction in (await session.scalars(query)).unique().all():
                result.append(
                    _mark_abandoned(transaction.to_model(with_user_flags=True, with_messages=with_messages), now)
                )

        return result

    @override
    async def get_transaction(
        self, id: str, /, *, username: str, now: Optional[datetime] = None
    ) -> Optional[Transaction]:
        user = await self.users.find_one_by_username(username)

        try:
            transaction = await self.transactions.find_one_by_id(
                id,
                with_messages=True,
                with_user_flags=user.id if user else False,
                with_tags=True,
            )
        except NoResultFound:
            return None

        return _mark_abandoned(transaction.to_model(with_user_flags=True, with_messages=True), now or datetime.now(UTC))

    @override
    async def transactions_grouped_by_time_bucket(
        self,
        *,
        endpoint: Optional[str] = None,
        time_bucket: str = TimeBucket.DAY.value,
        start_datetime: Optional[datetime] = None,
    ) -> list[TransactionsGroupedByTimeBucket]:
        time_bucket_values = [tb.value for tb in TimeBucket]
        if time_bucket not in time_bucket_values:
            raise ValueError(f"Invalid time bucket: {time_bucket}. Must be one of {', '.join(time_bucket_values)}.")

        c_started_at = SqlTransaction.started_at
        s_date = TruncDatetime(literal(time_bucket), c_started_at).label("tb")
        query = select(
            s_date,
            func.count(),
            func.sum(case((SqlTransaction.x_status_class.in_(("5xx", "ERR")), 1), else_=0)),
            func.sum(
                case(
                    (
                        and_(
                            SqlTransaction.x_cached is not None,
                            SqlTransaction.x_cached != "",
                        ),
                        1,
                    ),
                    else_=0,
                )
            ),
            func.avg(SqlTransaction.elapsed),
            func.avg(SqlTransaction.tpdex),
            func.count(SqlTransaction.tpdex),
        )

        if endpoint:
            query = query.where(SqlTransaction.endpoint.in_(valid_identifiers([endpoint])))

        if start_datetime:
            query = query.where(c_started_at >= start_datetime.astimezone(UTC))

        query = query.group_by(s_date).order_by(s_date.asc())
        async with self.begin() as session:
            result = await session.execute(query)
            return [
                TransactionsGroupedByTimeBucket(
                    datetime=ensure_datetime(row[0], UTC),
                    count=row[1],
                    errors=int(row[2]),
                    cached=int(row[3]),
                    meanDuration=row[4] if row[4] else 0,
                    # PostgreSQL averages integers as a decimal, which the API would send as a string
                    meanTpdex=None if row[5] is None else float(row[5]),
                    tpdexCount=row[6],
                )
                for row in result.fetchall()
            ]

    async def record_dropped(self, batches: dict[datetime, dict[str, int]]):
        """Writes all the values of all the batches in one transaction: all of them or none."""
        async with self.session_factory() as session:
            # Metrics first: creating one commits the session, which must not carry a half-written batch.
            kinds = {kind for counts in batches.values() for kind in counts}
            metric_ids = {kind: await self._dropped_metric_id(kind, session) for kind in sorted(kinds)}
            session.add_all(
                MetricValue(metric_id=metric_ids[kind], value=count, created_at=at)
                for at, counts in batches.items()
                for kind, count in counts.items()
            )
            try:
                await session.commit()
            except IntegrityError as exc:
                # Metrics are all resolved: what collides is a stored value, so an earlier attempt wrote it.
                raise DroppedAlreadyRecorded() from exc

    async def _dropped_metric_id(self, kind: str, session) -> int:
        name = f"{DROPPED_METRIC_PREFIX}{kind}"
        try:
            return (await self.metrics.find_or_create_one({"name": name}, session=session)).id
        except IntegrityError:
            # Another writer created the metric between our lookup and our insert.
            await session.rollback()
            return (await self.metrics.find_one({"name": name}, session=session)).id

    async def dropped_by_time_bucket(
        self, *, time_bucket: str, start_datetime: datetime | None = None
    ) -> dict[datetime, dict[str, int]]:
        s_date = TruncDatetime(literal(time_bucket), MetricValue.created_at).label("tb")
        query = (
            select(s_date, SqlMetric.name, func.sum(MetricValue.value))
            .join(SqlMetric, SqlMetric.id == MetricValue.metric_id)
            .where(SqlMetric.name.like(f"{DROPPED_METRIC_PREFIX}%"))
            .group_by(s_date, SqlMetric.name)
        )
        if start_datetime:
            query = query.where(MetricValue.created_at >= start_datetime.astimezone(UTC))

        result: dict[datetime, dict[str, int]] = {}
        async with self.begin() as session:
            for bucket, name, total in (await session.execute(query)).fetchall():
                kinds = result.setdefault(ensure_datetime(bucket, UTC), {})
                kinds[name.removeprefix(DROPPED_METRIC_PREFIX)] = int(total)
        return result

    async def get_usage(self):
        async with self.begin() as session:
            query = select(count(SqlTransaction.id)).where(
                SqlTransaction.started_at > (datetime.now(UTC) - timedelta(hours=24))
            )
            return (await session.execute(query)).scalar_one_or_none()

    @override
    async def set_user_flag(self, *, transaction_id: str, username: str, flag: int, value=True):
        """Sets or unsets a user flag on a transaction, idempotently. Raises NoResultFound if the transaction is unknown."""
        async with self.begin() as session:
            user = await self.users.find_one_by_username(username)
            transaction = await self.transactions.find_one_by_id(transaction_id)

            criteria = (
                SqlUserFlag.transaction_id == transaction.id,
                SqlUserFlag.user_id == user.id,
                SqlUserFlag.type == flag,
            )
            if not value:
                await session.execute(delete(SqlUserFlag).where(*criteria))
            else:
                # One statement, so that a simultaneous call cannot insert the same flag in between. Only the unique
                # constraint of the flag is let through: any other constraint error is raised.
                insert = postgresql.insert if self.engine.dialect.name == "postgresql" else sqlite.insert
                await session.execute(
                    insert(SqlUserFlag)
                    .values(transaction_id=transaction.id, user_id=user.id, type=flag)
                    .on_conflict_do_nothing(
                        index_elements=[SqlUserFlag.user_id, SqlUserFlag.transaction_id, SqlUserFlag.type]
                    )
                )

    async def ready(self):
        await self._is_ready.wait()

    @override
    async def create_users_once_ready(self, users: Iterable[str]):
        """Sets the list of users to be created once the database is ready."""
        if self._is_finalized:
            return

        async def defered_create_users():
            await self.ready()
            try:
                await self.create_users(users)
            except Exception as exc:
                logger.exception("Error while creating users", error=str(exc))

        task = asyncio.create_task(defered_create_users())
        self._user_tasks.add(task)
        task.add_done_callback(self._user_tasks.discard)

    async def create_users(self, users: Iterable[str]):
        async with self.begin() as session:
            for username in users:
                # Check if the username already exists
                result = await session.execute(select(SqlUser).where(SqlUser.username == username))
                existing_user = result.scalar_one_or_none()

                # If the username does not exist, create a new user
                if existing_user is None:
                    user = SqlUser()
                    user.username = username
                    session.add(user)
