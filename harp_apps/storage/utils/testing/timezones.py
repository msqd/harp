import asyncio
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

_ALTERATIONS = {
    "server": "ALTER SYSTEM",
    "database": "ALTER DATABASE {database}",
    "role": "ALTER ROLE {role}",
}


async def show(engine: AsyncEngine, setting: str) -> str:
    async with engine.connect() as conn:
        return (await conn.execute(text(f"SHOW {setting}"))).scalar_one()


@asynccontextmanager
async def postgresql_time_zone(engine: AsyncEngine, zone: str, *, level: str = "database"):
    """Give the PostgreSQL behind ``engine`` another time zone, for its server, database or role."""
    url = engine.url.render_as_string(hide_password=False)
    alter = _ALTERATIONS[level].format(database=engine.url.database, role=engine.url.username)
    # SQLAlchemy's own engines: they take the time zone PostgreSQL gives them
    admin = create_async_engine(url, isolation_level="AUTOCOMMIT")

    async def apply(change: str):
        async with admin.connect() as conn:
            await conn.execute(text(f"{alter} {change}"))
            if level == "server":
                await conn.execute(text("SELECT pg_reload_conf()"))

    async def wait_until_new_sessions_get_it():
        probe = create_async_engine(url)
        try:
            for _ in range(50):
                if await show(probe, "timezone") == zone:
                    return
                await probe.dispose()
                await asyncio.sleep(0.1)
            raise RuntimeError(f"PostgreSQL did not take the time zone {zone!r}")
        finally:
            await probe.dispose()

    try:
        await apply(f"SET timezone = '{zone}'")
        await wait_until_new_sessions_get_it()
        # the sessions already pooled keep the former time zone
        await engine.dispose()
        yield
    finally:
        await apply("RESET timezone")
        await admin.dispose()
