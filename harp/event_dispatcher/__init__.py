from typing import Optional

from whistle import AsyncEventDispatcher, IDispatchedEvent, IEvent, IListener

from harp import get_logger
from harp.utils.packages import get_qualified_name

__title__ = "Event Dispatcher"


class LoggingAsyncEventDispatcher(AsyncEventDispatcher):
    """
    Adds logging to AsyncEventDispatcher, should probably go into whistle 2.x (with a bit of reengineering).

    todo: choose logging level
    todo: add check for non-coroutines listeners which is wrong but leads to an undecypherable error message
    """

    def __init__(self, *, logger=None):
        self.logger = logger or get_logger(__name__)
        super().__init__()

    def add_listener(self, event_id: str, listener: IListener, /, *, priority: int = 0):
        self.logger.debug("👂 [Add]", event_id=event_id, listener=listener)
        super().add_listener(event_id, listener, priority=priority)

    async def adispatch(self, event_id: str, event: Optional[IEvent] = None, /) -> IDispatchedEvent:
        self.logger.debug("⚡️ [Dispatch]", event_id=event_id, event_type=type(event).__name__)
        try:
            return await super().adispatch(event_id, event)
        except Exception as e:
            self.logger.error(
                "⚡️ [Error]",
                event_id=event_id,
                event_type=type(event).__name__,
                error_type=get_qualified_name(e.__class__),
                error=str(e),
            )
            raise

    async def _adispatch(self, listeners, event):
        for listener in listeners:
            self.logger.debug("⚡️ [DispatchOne]", listener=listener)
            await listener(event)
            if event.propagation_stopped:
                break
