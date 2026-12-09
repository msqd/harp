"""What the http client logs at debug level about a proxied request follows the transaction's redaction, and never shows
the default credential headers in clear, including the ``Authorization`` built from the endpoint url."""

import base64
from datetime import UTC, datetime

import httpx
import pytest
from whistle import AsyncEventDispatcher

from harp.http import HttpRequest
from harp.models import Transaction
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.test_transports_debug_log import debug_log
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.proxy.adapters import HttpClientProxyAdapter

ENDPOINT_PASSWORD = "endpoint-secret-value"
API_KEY = "api-key-secret-value"
VISIBLE = "visible-trace-value"


async def _proxy(transport_type: str, transaction: Transaction, headers: dict) -> str:
    """Send one request through the proxy adapter to an endpoint with credentials in its url, return the json log."""
    transport = AsyncFilterableTransport(transport_class(transport_type)(), AsyncEventDispatcher())
    async with RawServer() as server, httpx.AsyncClient(transport=transport) as client:
        adapter = HttpClientProxyAdapter(client)
        request = HttpRequest(method="GET", path="/", headers=headers, body=b"")
        await request.aread()
        url = server.url.replace("http://", f"http://user:{ENDPOINT_PASSWORD}@")
        with debug_log("json") as output:
            response = await adapter.send(request, url, transaction=transaction)
            await response.aread()
            await response.aclose()
    return output.getvalue()


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_endpoint_credentials_and_headers_the_transaction_redacts_stay_out_of_the_debug_log(transport_type):
    transaction = Transaction(type="http", started_at=datetime.now(UTC))
    transaction.redaction.headers.add("X-Api-Key")

    logged = await _proxy(transport_type, transaction, {"X-Api-Key": API_KEY, "X-Trace": VISIBLE})

    basic = base64.b64encode(f"user:{ENDPOINT_PASSWORD}".encode()).decode()
    assert basic not in logged
    assert ENDPOINT_PASSWORD not in logged
    assert API_KEY not in logged
    assert VISIBLE in logged


@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_opting_authorization_out_of_storage_redaction_keeps_it_out_of_the_debug_log(transport_type):
    """The opt-out stores the header in clear for one endpoint; it does not send it to the log pipelines too."""
    transaction = Transaction(type="http", started_at=datetime.now(UTC))
    transaction.redaction.headers.discard("Authorization")
    transaction.redaction.headers.discard("Cookie")

    logged = await _proxy(transport_type, transaction, {"Cookie": "sid=cookie-secret-value", "X-Trace": VISIBLE})

    assert base64.b64encode(f"user:{ENDPOINT_PASSWORD}".encode()).decode() not in logged
    assert "cookie-secret-value" not in logged
    assert VISIBLE in logged
