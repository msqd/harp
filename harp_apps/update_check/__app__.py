import asyncio

from whistle import IAsyncEventDispatcher

from harp import get_logger
from harp.asgi.events import EVENT_CORE_STARTED
from harp.config import Application
from harp.config.events import OnBindEvent, OnBoundEvent, OnShutdownEvent

from .service import UpdateCheck
from .settings import UpdateCheckSettings

logger = get_logger(__name__)

UPDATE_CHECK_TASK = "update_check.task"


async def on_bind(event: OnBindEvent):
    event.container.add_instance(UpdateCheck(event.settings["update_check"]), UpdateCheck)


async def on_bound(event: OnBoundEvent):
    """
    Starts the checks once the server is started (the ASGI lifespan startup), never when the system is merely built
    for another command. The first check runs in the background: it does not hold the startup nor any request.
    """
    update_check = event.provider.get(UpdateCheck)

    async def on_started(_):
        event.provider.set(UPDATE_CHECK_TASK, asyncio.create_task(update_check.run()))

    event.provider.get(IAsyncEventDispatcher).add_listener(EVENT_CORE_STARTED, on_started)


async def on_shutdown(event: OnShutdownEvent):
    try:
        task = event.provider.get(UPDATE_CHECK_TASK)
    except Exception:
        return
    task.cancel()


application = Application(
    on_bind=on_bind,
    on_bound=on_bound,
    on_shutdown=on_shutdown,
    settings_type=UpdateCheckSettings,
)
