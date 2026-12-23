from operator import itemgetter
from typing import Iterable

from sqlalchemy import text


def without_nul(value: str) -> str:
    """Free text for a query, without NUL bytes: PostgreSQL refuses them in text, SQLite keeps them."""
    return value.replace("\x00", "")


def is_valid_identifier(value: str) -> bool:
    """Whether one identifier can be matched, see :func:`valid_identifiers`."""
    return "\x00" not in value


def valid_identifiers(values: Iterable[str]) -> list[str]:
    """
    Identifiers (ids, endpoints) that can be matched. One holding a NUL byte can equal no stored value (PostgreSQL
    refuses it in text), so it is dropped, never stripped: stripping would alias another record.
    """
    return [value for value in values if is_valid_identifier(value)]


async def run_sql(engine, sql, *, autocommit=True):
    if isinstance(sql, str):
        sql = text(sql)
    async with engine.connect() as conn:
        result = await conn.execute(sql)
        if autocommit:
            await conn.commit()
    return result


_get0 = itemgetter(0)


async def run_postgres_explain_analyze(engine, sql):
    return "\n".join(map(_get0, (await run_sql(engine, "EXPLAIN ANALYZE " + sql)).fetchall()))
