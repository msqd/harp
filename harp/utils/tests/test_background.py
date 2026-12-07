import asyncio

from harp.utils.background import AsyncWorkerQueue


class RaisingIdleQueue(AsyncWorkerQueue):
    idle_interval = 0.01

    def __init__(self):
        super().__init__()
        self.idle_calls = 0

    def on_idle(self):
        self.idle_calls += 1
        raise ValueError("boom")


async def test_raising_on_idle_leaves_the_consumer_alive(caplog):
    queue = RaisingIdleQueue()
    await asyncio.sleep(0.1)
    assert queue.idle_calls >= 2  # ticked again after the first failure

    done = asyncio.Event()

    async def job():
        done.set()

    await queue.push(job)
    await asyncio.wait_for(done.wait(), 1)
    assert "boom" in caplog.text
    await queue.close()
