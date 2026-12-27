"""
The dataset behind the recorded answers of the dashboard API (``test_recorded_fixtures.py``), on which the pages of the
dashboard being rebuilt are tested. Small, and holding each case a page has to show. Every value is synthetic.

Everything is dated from :data:`NOW`, at which the recording freezes the clock.
"""

from datetime import UTC, datetime, timedelta

from harp.models import Blob, Message, Transaction
from harp_apps.proxy.settings import Proxy
from harp_apps.storage.models import Metric, MetricValue

NOW = datetime(2026, 10, 1, 12, 30, tzinfo=UTC)

# as long as the storage takes an endpoint name
LONG_ENDPOINT = "customer-notification-prefs-eu-1"
LONG_PATH = "/v1/organizations/org_7f3a9c2e/customers/cus_51d8b0a4/notification-preferences" + "/channels/email" * 8
LONG_TAG = "2026.10.01-canary.eu-west-1.blue+build.4f0c1d9e8b7a6f5e4d3c2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a2f1e0d"

# One value in ``break_on`` and one failure reason per remote: the API lists both in an order that changes from a
# process to the next.
ENDPOINTS = [
    {
        # three remotes, one per state: up, down (with its reason) and being checked, the last one in the fallback pool
        "name": "orders",
        "port": 4000,
        "description": "Orders API of the fixtures",
        "remote": {
            "break_on": ["http_5xx"],
            "check_after": 3600,
            "endpoints": [
                {"url": "http://orders-a.invalid/"},
                {"url": "http://orders-b.invalid/", "liveness": {"type": "naive", "failure_threshold": 1}},
                {
                    # credentials in a url, as a page shows them: masked
                    "url": "http://user:synthetic@orders-c.invalid/",  # pragma: allowlist secret
                    "pools": ["fallback"],
                    "liveness": {"type": "leaky", "rate": 2, "capacity": 30, "threshold": 5},
                },
            ],
            "probe": {"path": "/health", "timeout": 5},
        },
    },
    # no description, no probe, one remote
    {
        "name": "search",
        "port": 4001,
        "remote": {"break_on": ["network_error"], "endpoints": [{"url": "https://search.invalid/"}]},
    },
    # no remote and no port: a custom controller
    {"name": "internal", "controller": "harp.controllers.RoutingController"},
    {
        "name": LONG_ENDPOINT,
        "port": 4002,
        "remote": {"break_on": ["network_error"], "endpoints": [{"url": "http://notification-preferences.invalid/"}]},
    },
]


#: Who is signed in on the dashboard, and whose flags the transactions show. A throwaway, for the recording only.
USER, PASSWORD = "jane", "synthetic"  # pragma: allowlist secret


def _id(name: str) -> str:
    """A transaction id a page author can read, as long as a real one."""
    return f"tx{name}".ljust(27, "0")


#: 2xx, scored, flagged, tagged, JSON request and response bodies
SUCCESS = _id("Success")
#: 2xx answered by the cache, HTML body
CACHED = _id("Cached")
#: 2xx, binary body
BINARY = _id("Binary")
#: 4xx
CLIENT_ERROR = _id("Http4xx")
#: 5xx
SERVER_ERROR = _id("Http5xx")
#: ERR: no response at all, an error message instead, without headers nor body
NETWORK_ERROR = _id("NetworkError")
#: unfinished and recent: counted as in progress by the list, never a row of it. No tpdex, no duration
IN_PROGRESS = _id("InProgress")
#: unfinished and old: listed with the ``abandoned`` marker. No tpdex, no duration
ABANDONED = _id("Abandoned")
#: its response body is not in the blob storage
MISSING_BLOB = _id("MissingBlob")
#: days old, without endpoint, message nor tpdex
NO_ENDPOINT = _id("NoEndpoint")
#: a long path, endpoint name and tag, to see what a page does of them
LONG = _id("Long")

#: The response row has neither headers nor body: the origin answered ``no-store``
NO_STORE = _id("NoStore")
#: the caller asked ``no-store``: no headers nor body on any row
NO_STORE_SENT = _id("NoStoreRequest")
#: the response body is cut at the recording limit
TRUNCATED = _id("Truncated")
#: the request body is cut at the recording limit
TRUNCATED_REQUEST = _id("TruncatedRequest")
#: a rule kept the request out of storage: the response is the only row
SKIP_REQUEST = _id("SkipRequest")
#: a rule kept the response out of storage
SKIP_RESPONSE = _id("SkipResponse")
#: a rule kept both bodies out of storage
SKIP_BODIES = _id("SkipBodies")
#: a rule kept the headers out of storage, on the request (forwarded or not) and on the response
SKIP_HEADERS = _id("SkipHeaders")
#: stored under pressure, without bodies
SHED_BODIES = _id("ShedBodies")
#: stored under more pressure, without any message
SHED_MESSAGES = _id("ShedMessages")
#: the client left before the end of the response body
CLIENT_GONE = _id("ClientGone")
#: the upstream broke the connection before the end of the response body
UPSTREAM_GONE = _id("UpstreamGone")
#: refused while its body was read, over the memory budget: an error and a response, no request row
OVER_BUDGET = _id("OverBudget")

#: As many bytes of a body as the recorded instance stores: low, so that the bodies cut at it stay small.
RECORDING_LIMIT = 128

#: Ordinary transactions, older than the ones above, so that the list has a second page.
OLDER = [_id(f"Older{number:02}") for number in range(22)]

#: File name of the recorded detail of each transaction.
TRANSACTIONS = {
    "success": SUCCESS,
    "cached": CACHED,
    "binary": BINARY,
    "http-4xx": CLIENT_ERROR,
    "http-5xx": SERVER_ERROR,
    "network-error": NETWORK_ERROR,
    "in-progress": IN_PROGRESS,
    "abandoned": ABANDONED,
    "missing-blob": MISSING_BLOB,
    "no-endpoint": NO_ENDPOINT,
    "long": LONG,
    "no-store": NO_STORE,
    "no-store-request": NO_STORE_SENT,
    "truncated": TRUNCATED,
    "truncated-request": TRUNCATED_REQUEST,
    "skip-request": SKIP_REQUEST,
    "skip-response": SKIP_RESPONSE,
    "skip-bodies": SKIP_BODIES,
    "skip-headers": SKIP_HEADERS,
    "shed-bodies": SHED_BODIES,
    "shed-messages": SHED_MESSAGES,
    "client-disconnected": CLIENT_GONE,
    "upstream-disconnected": UPSTREAM_GONE,
    "over-budget": OVER_BUDGET,
}


def _cut(prefix: str) -> str:
    """A JSON document longer than the recording limit, as much of it as is stored."""
    return (prefix + ", ".join(f'"item-{number:03}"' for number in range(40)))[:RECORDING_LIMIT]


_CUT_JSON_BODY = ("content-type: application/json", "content-length: 512")

#: A blob id a message refers to and that the storage does not hold.
MISSING_BLOB_ID = "0" * 40


def _blob(data: str | bytes, content_type: str | None) -> Blob:
    return Blob.from_data(data, content_type=content_type)


def _headers(*lines: str) -> Blob:
    return _blob("\n".join(lines), "http/headers")


def _request_headers(*lines: str) -> Blob:
    return _headers("host: proxy.invalid", "accept: application/json", "user-agent: fixtures", *lines)


def _forwarded_headers(host: str, *lines: str) -> Blob:
    """What HARP sends to the remote: its own host and user agent, and who it forwards for."""
    return _headers(
        "connection: keep-alive",
        f"host: {host}",
        "user-agent: harp/1.2.3",
        "accept: application/json",
        *lines,
        "accept-encoding: gzip, deflate",
        "x-forwarded-for: 192.0.2.1",
        "forwarded: for=192.0.2.1",
    )


def _response_headers(content_type: str, *lines: str, cache: str = "MISS") -> Blob:
    return _headers(f"content-type: {content_type}", *lines, f"x-cache: {cache}")


_JSON_BODY = ("content-type: application/json", "content-length: 37")

#: A 1x1 transparent PNG.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d4944415478da63000100000005000100"
    "0d0a2db40000000049454e44ae426082"
)

#: File name of each recorded blob.
BLOBS = {
    "success": _blob('{"id": 1, "status": "paid", "total": 12.5, "note": null}', "application/json"),
    "json-request": _blob('{"id": 1, "items": ["café", "thé"]}', "application/json"),
    "html": _blob("<!doctype html>\n<title>Results</title>\n<h1>Results</h1>\n", "text/html"),
    "binary": _blob(PNG, "image/png"),
    "json-error": _blob('{"error": "no such order"}', "application/json"),
    # the body of a request without one
    "empty-body": _blob(b"", None),
    "request-headers": _request_headers(),
    "json-request-headers": _request_headers(*_JSON_BODY),
    "no-cache-request-headers": _request_headers("cache-control: no-cache"),
    "forwarded-headers": _forwarded_headers("orders-a.invalid"),
    "json-forwarded-headers": _forwarded_headers("orders-a.invalid", *_JSON_BODY),
    "search-forwarded-headers": _forwarded_headers("search.invalid"),
    "no-cache-forwarded-headers": _forwarded_headers("search.invalid", "cache-control: no-cache"),
    "long-forwarded-headers": _forwarded_headers("notification-preferences.invalid"),
    "response-headers": _response_headers("application/json"),
    "cached-response-headers": _response_headers("text/html", "cache-control: max-age=600", "age: 30", cache="HIT"),
    "binary-response-headers": _response_headers("image/png"),
    "truncated": _blob(_cut('{"results": ['), "application/json"),
    "truncated-request": _blob(_cut('{"items": ['), "application/json"),
    "truncated-request-headers": _request_headers(*_CUT_JSON_BODY),
    "truncated-forwarded-headers": _forwarded_headers("orders-a.invalid", *_CUT_JSON_BODY),
    # what was read of a response whose end never came
    "partial": _blob('{"results": [{"id": 1}, {"id": 2}, {"id', "application/json"),
    "over-budget-error": _blob("RequestBodyOverBudget: Request body over memory budget", None),
    "over-budget-response-headers": _headers("Retry-After: 1", "Connection: close", "content-type: text/plain"),
    "over-budget": _blob("Request body over memory budget", "text/plain"),
    # an error answered by HARP itself has no headers, and its description for a body
    "error-headers": _headers(),
    "network-error": _blob(
        "ConnectError: Cannot connect to host search.invalid:443 ssl:default [Connect call failed]", None
    ),
}


def _exchange(
    transaction_id,
    at,
    request,
    status=None,
    *,
    error=None,
    elapsed=125,
    headers="request-headers",
    request_body="empty-body",
    forwarded="forwarded-headers",
    response_body="success",
    response_headers="response-headers",
    omit=(),
):
    """The messages of a transaction as the proxy records them. Without ``forwarded``, it was answered by the cache;
    without ``status`` nor ``error``, it is not finished. ``omit`` names what was not stored: a message (``"response"``)
    or a part of one (``"response.body"``)."""

    def message(kind, summary, headers, body, after):
        return Message(
            transaction_id=transaction_id,
            kind=kind,
            summary=summary,
            headers=None if f"{kind}.headers" in omit else BLOBS[headers].id,
            body=None if f"{kind}.body" in omit else body,
            created_at=at + timedelta(milliseconds=after),
        )

    line = f"{request} HTTP/1.1"
    messages = [message("request", line, headers, BLOBS[request_body].id, 0)]
    if forwarded:
        messages.append(message("forwarded-request", line, forwarded, None, 1))
    if status:
        body = MISSING_BLOB_ID if response_body == "missing" else BLOBS[response_body].id
        messages.append(message("response", f"HTTP/1.1 {status}", response_headers, body, elapsed))
    if error:
        messages.append(message("error", error, "error-headers", BLOBS["network-error"].id, elapsed))
    return [message for message in messages if message.kind not in omit]


def _refused_over_budget(transaction_id, at):
    """What the proxy records of a request whose body it refused while reading it."""
    rows = (
        ("error", "Request body over memory budget", "error-headers", "over-budget-error"),
        ("response", "HTTP/1.1 503 Service Unavailable", "over-budget-response-headers", "over-budget"),
    )
    return [
        Message(
            transaction_id=transaction_id,
            kind=kind,
            summary=summary,
            headers=BLOBS[headers].id,
            body=BLOBS[body].id,
            created_at=at + timedelta(milliseconds=after),
        )
        for after, (kind, summary, headers, body) in enumerate(rows)
    ]


def _headers_and_bodies(*kinds):
    return tuple(f"{kind}.{part}" for kind in kinds for part in ("headers", "body"))


#: What was not stored of each transaction carrying a marker, and what its messages hold instead of the usual.
MARKED = {
    NO_STORE: ("GET", {"no-store-response"}, {"omit": _headers_and_bodies("response")}),
    NO_STORE_SENT: (
        "POST",
        {"no-store-request", "no-store-response"},
        {"omit": _headers_and_bodies("request", "forwarded-request", "response")},
    ),
    TRUNCATED: ("GET", {"truncated-response-body"}, {"response_body": "truncated"}),
    TRUNCATED_REQUEST: (
        "POST",
        {"truncated-request-body"},
        {
            "headers": "truncated-request-headers",
            "request_body": "truncated-request",
            "forwarded": "truncated-forwarded-headers",
        },
    ),
    SKIP_REQUEST: ("GET", {"skip-request-storage"}, {"omit": ("request", "forwarded-request")}),
    SKIP_RESPONSE: ("GET", {"skip-response-storage"}, {"omit": ("response",)}),
    SKIP_BODIES: (
        "POST",
        {"skip-request-body-storage", "skip-response-body-storage"},
        {"omit": ("request.body", "response.body")},
    ),
    SKIP_HEADERS: (
        "POST",
        {"skip-request-headers-storage", "skip-response-headers-storage"},
        {"request_body": "json-request", "omit": ("request.headers", "forwarded-request.headers", "response.headers")},
    ),
    SHED_BODIES: ("POST", {"shed-bodies"}, {"omit": ("request.body", "response.body")}),
    SHED_MESSAGES: ("POST", {"shed-messages"}, {"omit": ("request", "forwarded-request", "response")}),
    CLIENT_GONE: ("GET", {"client-disconnected"}, {"response_body": "partial"}),
    UPSTREAM_GONE: ("GET", {"upstream-disconnected"}, {"response_body": "partial"}),
    OVER_BUDGET: ("POST", {"over-budget-request-body"}, None),
}


async def seed_transactions(storage):
    async def transaction(id, *, ago, endpoint, method, status_class=None, finished=True, messages=(), **values):
        started_at = NOW - ago
        extras = {"method": method, "status_class": status_class, **values.pop("extras", {})}
        await storage.transactions.create(
            Transaction(
                id=id,
                type="http",
                endpoint=endpoint,
                started_at=started_at,
                finished_at=started_at + timedelta(milliseconds=values.get("elapsed") or 0) if finished else None,
                extras=extras,
                **{key: value for key, value in values.items() if key != "tags"},
            )
        )
        for message in messages:
            await storage.messages.create(message)

    async def tag(id, tags):
        await storage.transactions.set_tags(await storage.transactions.find_one_by_id(id), tags)

    minute, hour = timedelta(minutes=1), timedelta(hours=1)

    await transaction(
        IN_PROGRESS,
        ago=minute,
        endpoint="orders",
        method="GET",
        finished=False,
        extras={"remote": "http://orders-a.invalid/"},
        messages=_exchange(IN_PROGRESS, NOW - minute, "GET /orders/export"),
    )
    await transaction(
        SUCCESS,
        ago=5 * minute,
        endpoint="orders",
        method="POST",
        status_class="2xx",
        elapsed=125.0,
        ttfb=90.5,
        tpdex=98,
        extras={"remote": "http://orders-a.invalid/"},
        messages=_exchange(
            SUCCESS,
            NOW - 5 * minute,
            "POST /orders",
            "201 Created",
            headers="json-request-headers",
            request_body="json-request",
            forwarded="json-forwarded-headers",
        ),
    )
    await tag(SUCCESS, {"env": "staging", "team": "billing"})
    await storage.set_user_flag(transaction_id=SUCCESS, username=USER, flag=1)
    await transaction(
        CACHED,
        ago=10 * minute,
        endpoint="search",
        method="GET",
        status_class="2xx",
        elapsed=2.0,
        ttfb=1.5,
        tpdex=100,
        extras={"cached": True, "remote": "https://search.invalid/"},
        messages=_exchange(
            CACHED,
            NOW - 10 * minute,
            "GET /?q=th%C3%A9",
            "200 OK",
            elapsed=2,
            forwarded=None,
            response_body="html",
            response_headers="cached-response-headers",
        ),
    )
    await tag(CACHED, {"env": "production"})
    await transaction(
        BINARY,
        ago=15 * minute,
        endpoint="search",
        method="GET",
        status_class="2xx",
        elapsed=250.0,
        ttfb=200.0,
        tpdex=94,
        extras={"remote": "https://search.invalid/", "no_cache": True},
        messages=_exchange(
            BINARY,
            NOW - 15 * minute,
            "GET /logo.png",
            "200 OK",
            elapsed=250,
            headers="no-cache-request-headers",
            forwarded="no-cache-forwarded-headers",
            response_body="binary",
            response_headers="binary-response-headers",
        ),
    )
    await transaction(
        CLIENT_ERROR,
        ago=hour,
        endpoint="orders",
        method="GET",
        status_class="4xx",
        elapsed=500.0,
        ttfb=400.0,
        tpdex=60,
        extras={"remote": "http://orders-a.invalid/"},
        messages=_exchange(
            CLIENT_ERROR, NOW - hour, "GET /orders/404", "404 Not Found", elapsed=500, response_body="json-error"
        ),
    )
    await transaction(
        ABANDONED,
        ago=2 * hour,
        endpoint="orders",
        method="DELETE",
        finished=False,
        extras={"remote": "http://orders-a.invalid/"},
        messages=_exchange(ABANDONED, NOW - 2 * hour, "DELETE /orders/3"),
    )
    await transaction(
        SERVER_ERROR,
        ago=3 * hour,
        endpoint="orders",
        method="PUT",
        status_class="5xx",
        elapsed=2000.0,
        ttfb=1500.0,
        tpdex=20,
        extras={"remote": "http://orders-a.invalid/"},
        messages=_exchange(
            SERVER_ERROR,
            NOW - 3 * hour,
            "PUT /orders/1",
            "503 Service Unavailable",
            elapsed=2000,
            response_body="json-error",
        ),
    )
    at = NOW - 4 * hour
    await transaction(
        NETWORK_ERROR,
        ago=4 * hour,
        endpoint="search",
        method="GET",
        status_class="ERR",
        elapsed=8.0,
        ttfb=8.0,
        tpdex=0,
        extras={"remote": "https://search.invalid/"},
        messages=_exchange(
            NETWORK_ERROR,
            at,
            "GET /?q=down",
            error="Unavailable",
            elapsed=8,
            forwarded="search-forwarded-headers",
        ),
    )
    await transaction(
        MISSING_BLOB,
        ago=26 * hour,
        endpoint="orders",
        method="GET",
        status_class="2xx",
        elapsed=125.0,
        tpdex=98,
        extras={"remote": "http://orders-a.invalid/"},
        messages=_exchange(MISSING_BLOB, NOW - 26 * hour, "GET /orders/2", "200 OK", response_body="missing"),
    )
    await transaction(
        NO_ENDPOINT, ago=timedelta(days=3), endpoint=None, method="PATCH", status_class="2xx", elapsed=64.0
    )
    await transaction(
        LONG,
        ago=20 * minute,
        endpoint=LONG_ENDPOINT,
        method="GET",
        status_class="2xx",
        elapsed=125.0,
        ttfb=90.0,
        tpdex=98,
        extras={"remote": "http://notification-preferences.invalid/"},
        messages=_exchange(LONG, NOW - 20 * minute, f"GET {LONG_PATH}", "200 OK", forwarded="long-forwarded-headers"),
    )
    await tag(LONG, {"release-candidate": LONG_TAG})

    # one per marker, more than a week old too: on the first page, and out of the overview
    for number, (id, (method, markers, exchange)) in enumerate(MARKED.items()):
        ago = timedelta(days=7, hours=1, minutes=number)
        path = f"/orders/{id.removeprefix('tx').rstrip('0').lower()}"
        refused = exchange is None
        await transaction(
            id,
            ago=ago,
            endpoint="orders",
            method=method,
            status_class="ERR" if refused else "2xx",
            elapsed=4.0 if refused else 125.0,
            ttfb=4.0 if refused else 90.0,
            tpdex=0 if refused else 98,
            markers=markers,
            extras={} if refused else {"remote": "http://orders-a.invalid/"},
            messages=_refused_over_budget(id, NOW - ago)
            if refused
            else _exchange(id, NOW - ago, f"{method} {path}", "200 OK", **exchange),
        )

    # ordinary traffic of more than a week ago: out of the overview, on the list after everything above
    for number, id in enumerate(OLDER):
        ago = timedelta(days=8, minutes=number)
        await transaction(
            id,
            ago=ago,
            endpoint="orders",
            method="GET",
            status_class="2xx",
            elapsed=125.0,
            ttfb=90.0,
            tpdex=98,
            extras={"remote": "http://orders-a.invalid/"},
            messages=_exchange(id, NOW - ago, f"GET /orders/{number + 10}", "200 OK"),
        )


#: What an instance under load stores of a transaction when the pressure changes in the middle of it.
SHED_RESPONSE, SHED_REQUEST = _id("ShedResponse"), _id("ShedRequest")
SHED_APART = {SHED_RESPONSE: ("response",), SHED_REQUEST: ("request", "forwarded-request")}


async def seed_shed_apart(storage):
    """On an instance of their own: the pages of the other one stay as they are."""
    for number, (id, omit) in enumerate(SHED_APART.items()):
        started_at = NOW - timedelta(minutes=5 + number)
        await storage.transactions.create(
            Transaction(
                id=id,
                type="http",
                endpoint="orders",
                started_at=started_at,
                finished_at=started_at + timedelta(milliseconds=125),
                elapsed=125.0,
                ttfb=90.0,
                tpdex=98,
                markers={"shed-messages"},
                extras={"method": "GET", "status_class": "2xx", "remote": "http://orders-a.invalid/"},
            )
        )
        for message in _exchange(id, started_at, "GET /orders", "200 OK", omit=omit):
            await storage.messages.create(message)


#: Tags whose name or value would break a page showing them, or an address holding them.
HOSTILE_TAGS = {
    "bidi": "invoice\u202efdp.exe",
    "callback": "http://host:80/a,b?c=d&e=f",
    "control": "a\x07b\nc",
    "empty": "",
    "long": "x" * 255,
    "<b>markup</b>": "<img src=x onerror=alert(1)>",
}


async def seed_hostile(storage):
    """On an instance of its own, as :func:`seed_shed_apart`."""
    started_at = NOW - timedelta(minutes=5)
    await storage.transactions.create(
        Transaction(
            id=_id("Hostile"),
            type="http",
            endpoint="<script>alert(1)</script>",
            started_at=started_at,
            finished_at=started_at + timedelta(milliseconds=125),
            elapsed=125.0,
            tpdex=98,
            extras={"method": "GET", "status_class": "2xx"},
        )
    )
    await storage.transactions.set_tags(await storage.transactions.find_one_by_id(_id("Hostile")), HOSTILE_TAGS)


async def seed_storage_figures(storage):
    """Items dropped under pressure (a partial bucket of the overview), and the last sample of the janitor."""
    await storage.record_dropped({NOW - timedelta(hours=2): {"transactions": 3, "messages": 6}})
    async with storage.session_factory() as session:
        samples = {
            "storage.transactions": 10,
            "storage.messages": 15,
            "storage.blobs": 7,
            "storage.blobs.orphans": None,
        }
        metrics = {name: Metric(name=name) for name in samples}
        session.add_all(metrics.values())
        await session.flush()
        session.add_all(
            MetricValue(metric_id=metrics[name].id, value=value, created_at=NOW) for name, value in samples.items()
        )
        await session.commit()


def set_remote_states(proxy: Proxy):
    """``orders`` has a remote up, one down and one being checked; ``search`` is up."""
    orders, search = (endpoint.remote for endpoint in proxy.endpoints[:2])
    orders.set_up("http://orders-a.invalid/")
    orders["http://orders-b.invalid/"].failure("CONNECT_ERROR")
    orders.refresh()
    search.set_up("https://search.invalid/")
    proxy.endpoints[-1].remote.set_up("http://notification-preferences.invalid/")


async def seed(system):
    storage = system.provider.get("storage")
    for blob in BLOBS.values():
        await system.provider.get("storage.blobs").put(blob)
    await seed_transactions(storage)
    await seed_storage_figures(storage)
    set_remote_states(system.provider.get(Proxy))
