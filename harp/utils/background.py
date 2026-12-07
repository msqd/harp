import asyncio
from inspect import iscoroutinefunction

from prometheus_client import Gauge

from harp import get_logger

logger = get_logger(__name__)


ASYNC_WORKER_QUEUE_BACKLOG_GAUGE = Gauge(
    "harp_async_worker_queue_backlog",
    "Number of items in the async worker queue.",
    ["queue_id"],
)


class AsyncWorkerQueue:
    #: Seconds without any job after which :meth:`on_idle` is called, or ``None`` to never tick.
    idle_interval: float | None = None

    def __init__(self):
        #: Monotonic clock, in seconds. The event loop clock unless a test injects its own.
        self.clock = asyncio.get_running_loop().time
        self._queue = asyncio.Queue()
        self.cleanup()
        self._task = asyncio.create_task(self())
        self._running = True

    async def __call__(self):
        while True:
            try:
                item, ignore_errors = await asyncio.wait_for(self._queue.get(), self.idle_interval)
            except TimeoutError:
                self._call_hook(self.on_idle)
                continue
            except RuntimeError:
                # queue is closed
                break
            try:
                await item()
            except Exception as e:
                if not ignore_errors:
                    logger.exception("Error while executing queued task", error=str(e))
            finally:
                self._queue.task_done()
                # Measure after each job: the backlog drains without any push.
                self.cleanup()
                self._call_hook(self.after_job)

    def _call_hook(self, hook):
        """Runs a hook; its failure is logged, never allowed to kill the consumer."""
        try:
            hook()
        except Exception as e:
            logger.exception("Error in a hook of the worker queue", hook=hook.__name__, error=str(e))

    def after_job(self):
        """Called after each job, once the backlog is measured."""

    def on_idle(self):
        """Called each time the consumer has waited :attr:`idle_interval` seconds without a job."""

    def cleanup(self):
        """Measures the backlog, and reports it in the ``harp_async_worker_queue_backlog`` gauge."""
        self._backlog = self._queue.qsize()
        if ASYNC_WORKER_QUEUE_BACKLOG_GAUGE:
            ASYNC_WORKER_QUEUE_BACKLOG_GAUGE.labels(id(self)).set(self._backlog)

    async def push(self, item, /, *, ignore_errors=False):
        if not self._running:
            raise RuntimeError("Queue is closed.")
        if not iscoroutinefunction(item):
            raise ValueError(f"Unknown item type: {type(item)}, expecting coroutine function.")

        await self._queue.put((item, ignore_errors))
        # Measure on push: a stalled consumer never gets to refresh it.
        self.cleanup()

    async def wait_until_empty(self):
        await self._queue.join()

    async def close(self):
        self._running = False
        await self.wait_until_empty()
        self._call_hook(self.on_idle)


def is_event_loop_running() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False
