"""A response header sent on several lines is recorded whole, and served whole by the dashboard API (#1589)."""

import httpx
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp.models.redaction import REDACTED
from harp_apps.dashboard.controllers.blobs import BlobsController
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.proxy.tests.test_upstream_transports import controller_for, read_all
from harp_apps.storage.worker import StorageAsyncWorkerQueue

REPLY = (
    b"HTTP/1.1 200 OK\r\nSet-Cookie: session=1\r\nSet-Cookie: csrf=2\r\nLink: </a>\r\nlink: </b>\r\n"
    b"Link: </a>\r\nContent-Type: application/json\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nok"
)


async def test_the_recorded_headers_keep_every_line(sql_storage, blob_storage):
    dispatcher = AsyncEventDispatcher()
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, blob_storage)
    worker.register_events(dispatcher)

    async with RawServer(REPLY) as server:
        controller = controller_for(server.url, httpx.AsyncHTTPTransport(), dispatcher=dispatcher)
        await read_all(await controller(HttpRequest()))
        await worker.wait_until_empty()

    [transaction] = await sql_storage.get_transaction_list(username="anonymous", with_messages=True)
    [response] = [message for message in transaction.messages if message.kind == "response"]
    served = await BlobsController(storage=blob_storage).get(response.headers)

    lines = served.body.decode().split("\n")
    assert [line for line in lines if line.startswith("set-cookie:")] == [f"set-cookie: {REDACTED}"] * 2
    assert [line for line in lines if line.startswith("link:")] == ["link: </a>", "link: </b>", "link: </a>"]
    assert (await blob_storage.get(response.body)).content_type == "application/json"
