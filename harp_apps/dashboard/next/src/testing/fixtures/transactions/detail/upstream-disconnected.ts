// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txUpstreamGone0000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 90.0,
    "id": "txUpstreamGone0000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-09-24T11:19:00Z",
    "finished_at": "2026-09-24T11:19:00.125000Z",
    "elapsed": 125.0,
    "tpdex": 98,
    "messages": [
      {
        "id": 55,
        "transaction_id": "txUpstreamGone0000000000000",
        "kind": "request",
        "summary": "GET /orders/upstreamgone HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
        "created_at": "2026-09-24T11:19:00Z"
      },
      {
        "id": 56,
        "transaction_id": "txUpstreamGone0000000000000",
        "kind": "forwarded-request",
        "summary": "GET /orders/upstreamgone HTTP/1.1",
        "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
        "created_at": "2026-09-24T11:19:00.001000Z"
      },
      {
        "id": 57,
        "transaction_id": "txUpstreamGone0000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
        "body": "16b1a6a506e84ab9e866c891c74afcd2cf88b78a",
        "created_at": "2026-09-24T11:19:00.125000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "GET",
      "remote": "http://orders-a.invalid/",
      "status_class": "2xx",
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": [
      "upstream-disconnected"
    ]
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
