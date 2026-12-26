"""
Fixed, invented data for the documentation captures.

Everything here is derived from constants and a seeded random generator: the same call always writes the same
transactions, so a capture only changes when the dashboard does.
"""

import json
import random
from datetime import UTC, datetime, timedelta

from httpx import codes
from sqlalchemy.ext.asyncio import create_async_engine

from harp.models import Blob, Transaction
from harp.utils.tpdex import tpdex
from harp_apps.storage.services.blob_storages.sql import SqlBlobStorage
from harp_apps.storage.services.sql import SqlStorage
from harp_apps.storage.settings import StorageSettings

#: The instant every capture pretends to be taken at (server clock and browser clock).
NOW = datetime(2026, 3, 12, 14, 30, tzinfo=UTC)

#: endpoint name: (weight, [(method, path, status, typical elapsed milliseconds)])
ENDPOINTS = {
    "payments": (
        3,
        [
            ("POST", "/v2/charges", 201, 412),
            ("POST", "/v2/charges", 402, 236),
            ("GET", "/v2/charges/1001", 200, 94),
            ("GET", "/v2/customers/42", 200, 81),
        ],
    ),
    "geocoding": (
        4,
        [
            ("GET", "/search?q=main+square", 200, 54),
            ("GET", "/search?q=station+road", 200, 47),
            ("GET", "/reverse?lat=0.5&lon=0.5", 200, 61),
        ],
    ),
    "weather": (
        2,
        [
            ("GET", "/forecast?city=northport", 200, 128),
            ("GET", "/forecast?city=eastfield", 200, 133),
            ("GET", "/forecast?city=nowhere", 404, 41),
            ("GET", "/forecast?city=northport", 503, 640),
        ],
    ),
}

REQUEST_HEADERS = "Host: {endpoint}.example.com\nAccept: application/json\nUser-Agent: shop-backend/4.2"
RESPONSE_HEADERS = "Content-Type: application/json\nServer: example\nCache-Control: max-age=60"
REQUEST_BODY = {"amount": 4200, "currency": "eur", "customer": 42}
RESPONSE_BODY = {"id": 1001, "object": "charge", "amount": 4200, "currency": "eur", "status": "succeeded"}

#: Transaction shown in the details capture: a payment, so that it has a request and a response body.
DETAILS_TRANSACTION_ID = "2gKXOnPpDLBrw0yJDGJ4g5r0000"
DETAILS = ("payments", ENDPOINTS["payments"][1][0])
FLAGGED_TRANSACTION_ID = "2gKXOnPpDLBrw0yJDGJ4g5r0001"


def build_transactions(count: int = 400):
    """Yield ``(transaction, (method, path, status))`` for each seeded transaction, the detailed one first."""
    rng = random.Random(2102)
    names = list(ENDPOINTS)
    weights = [ENDPOINTS[name][0] for name in names]

    for index in range(count):
        endpoint = rng.choices(names, weights)[0]
        request = rng.choice(ENDPOINTS[endpoint][1])
        # Dense in the last day, thinner over the rest of the week.
        span = 24 * 60 if rng.random() < 0.6 else 7 * 24 * 60
        minutes_ago = rng.uniform(1, span)
        if index == 0:
            # Recent enough to be at the top of the list.
            (endpoint, request), minutes_ago = DETAILS, 0.5
        method, path, status, typical = request
        elapsed = round(typical * rng.uniform(0.8, 1.25), 1)
        started_at = NOW - timedelta(minutes=minutes_ago)
        transaction = Transaction(
            id=f"2gKXOnPpDLBrw0yJDGJ4g5r{index:04d}",
            type="http",
            endpoint=endpoint,
            started_at=started_at,
            finished_at=started_at + timedelta(milliseconds=elapsed),
            elapsed=elapsed,
            tpdex=tpdex(elapsed),
            extras={
                "method": method,
                "status_class": f"{status // 100}xx",
                "cached": method == "GET" and status == 200 and rng.random() < 0.3,
            },
        )
        yield transaction, (method, path, status)


async def seed(url: str) -> None:
    """Write the fixed data into the (already migrated) database at ``url``."""
    engine = create_async_engine(url)
    blob_storage = SqlBlobStorage(engine)
    storage = SqlStorage(engine, blob_storage, StorageSettings(url=url))
    await storage.initialize()

    async def put(data, content_type) -> str:
        return (await blob_storage.put(Blob.from_data(data, content_type=content_type))).id

    request_headers = {
        endpoint: await put(REQUEST_HEADERS.format(endpoint=endpoint), "http/headers") for endpoint in ENDPOINTS
    }
    response_headers = await put(RESPONSE_HEADERS, "http/headers")
    request_body = await put(json.dumps(REQUEST_BODY, indent=2).encode(), "application/json")
    response_body = await put(json.dumps(RESPONSE_BODY, indent=2).encode(), "application/json")

    for transaction, (method, path, status) in build_transactions():
        await storage.transactions.create(transaction.as_storable_dict())
        await storage.messages.create(
            {
                "transaction_id": transaction.id,
                "kind": "request",
                "summary": f"{method} {path} HTTP/1.1",
                "headers": request_headers[transaction.endpoint],
                **({"body": request_body} if method == "POST" else {}),
                "created_at": transaction.started_at,
            }
        )
        await storage.messages.create(
            {
                "transaction_id": transaction.id,
                "kind": "response",
                "summary": f"HTTP/1.1 {status} {codes.get_reason_phrase(status)}",
                "headers": response_headers,
                "body": response_body,
                "created_at": transaction.finished_at,
            }
        )

    await storage.set_user_flag(transaction_id=FLAGGED_TRANSACTION_ID, username="anonymous", flag=1)
    await engine.dispose()
