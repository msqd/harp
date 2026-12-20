"""The debug line logged for every outgoing request never shows a credential header in clear, in any log format."""

import json

import httpx
import pytest
from whistle import AsyncEventDispatcher

from harp._logging import LOGGING_FORMATTERS
from harp_apps.http_client.tests.logs import debug_log
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.http_client.tests.transports import TRANSPORT_TYPES, transport_class
from harp_apps.http_client.transports import AsyncFilterableTransport

COOKIE = "sid=cookie-secret-value"
BEARER = "Bearer authorization-secret-value"
PROXY_BEARER = "Bearer proxy-secret-value"
VISIBLE = "visible-trace-value"


@pytest.mark.parametrize("log_format", sorted(LOGGING_FORMATTERS))
@pytest.mark.parametrize("transport_type", TRANSPORT_TYPES)
async def test_credential_headers_are_redacted_in_the_debug_log(transport_type, log_format):
    transport = AsyncFilterableTransport(transport_class(transport_type)(), AsyncEventDispatcher())
    async with RawServer() as server, httpx.AsyncClient(transport=transport) as client:
        with debug_log(log_format) as output:
            response = await client.get(
                server.url,
                headers={
                    "Cookie": COOKIE,
                    "Authorization": BEARER,
                    "Proxy-Authorization": PROXY_BEARER,
                    "X-Trace": VISIBLE,
                },
            )
            await response.aread()

    logged = output.getvalue()
    for secret in ("cookie-secret-value", "authorization-secret-value", "proxy-secret-value"):
        assert secret not in logged
    assert VISIBLE in logged
    assert "REDACTED" in logged
    if log_format == "json":
        (headers,) = [line["headers"] for line in map(json.loads, logged.splitlines()) if "headers" in line]
        assert headers["cookie"] == headers["authorization"] == headers["proxy-authorization"] == "REDACTED"
        assert headers["x-trace"] == VISIBLE
