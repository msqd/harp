"""A request refused for a control character in a header is recorded, whatever the database (#1843)."""

import pytest
from whistle import AsyncEventDispatcher

from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.proxy.tests.test_invalid_request_header import get, proxy
from harp_apps.storage.worker import StorageAsyncWorkerQueue


@pytest.mark.parametrize("blob_storage", ["sql"], indirect=True)
async def test_the_refused_request_is_recorded_with_its_headers(sql_storage, blob_storage):
    dispatcher = AsyncEventDispatcher()
    worker = StorageAsyncWorkerQueue(sql_storage.engine, sql_storage, blob_storage)
    worker.register_events(dispatcher)
    characters = bytes([*range(0x01, 0x09), *range(0x0E, 0x20), 0x7F])

    async with RawServer() as origin, proxy(origin.url, dispatcher=dispatcher) as (port, _):
        status, _ = await get(
            port,
            b"x-other: a" + characters + b"b",
            b"x-harp-team: a\x1bb",
            b"Content-Type: a\x01b",
        )
        await worker.wait_until_empty()

    assert status == 400
    transaction = (await sql_storage.get_transaction_list(username="anonymous", with_messages=True))[0]
    request, error = sorted(transaction.messages, key=lambda message: message.kind != "request")
    assert error.kind == "error"
    headers = await blob_storage.get(request.headers)
    assert b"x-other: a" + characters + b"b" in headers.data
