import asyncio
from os.path import dirname
from pathlib import Path

from harp import get_logger
from harp.config import Application, OnBindEvent, OnShutdownEvent

from .settings import HttpClientSettings


# Not `__name__`: the `harp_apps.http_client` logger is quiet by default, and this line is for every operator.
logger = get_logger("harp.http_client")


def _loop_name() -> str:
    loop_type = type(asyncio.get_running_loop())
    return f"{loop_type.__module__}.{loop_type.__qualname__}"


async def on_bind(event: OnBindEvent):
    logger.info(
        "🔌 upstream transport",
        transport=event.settings["http_client"].transport.type,
        event_loop=_loop_name(),
    )

    # Load service definitions, bound to our settings.
    event.container.load(
        Path(dirname(__file__)) / "services.yml",
        bind_settings=event.settings["http_client"],
    )


async def on_shutdown(event: OnShutdownEvent):
    # Closes the transport too: aiohttp warns about every unclosed session.
    await event.provider.get("http_client").aclose()


application = Application(
    dependencies=[],
    on_bind=on_bind,
    on_shutdown=on_shutdown,
    settings_type=HttpClientSettings,
)
