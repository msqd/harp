// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txHttp5xx000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 1500.0,
    "id": "txHttp5xx000000000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-10-01T09:30:00Z",
    "finished_at": "2026-10-01T09:30:02Z",
    "elapsed": 2000.0,
    "tpdex": 20,
    "messages": [
      {
        "id": 16,
        "transaction_id": "txHttp5xx000000000000000000",
        "kind": "request",
        "summary": "PUT /orders/1 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
        "created_at": "2026-10-01T09:30:00Z"
      },
      {
        "id": 17,
        "transaction_id": "txHttp5xx000000000000000000",
        "kind": "forwarded-request",
        "summary": "PUT /orders/1 HTTP/1.1",
        "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
        "created_at": "2026-10-01T09:30:00.001000Z"
      },
      {
        "id": 18,
        "transaction_id": "txHttp5xx000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 503 Service Unavailable",
        "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
        "body": "c17f60eac8c686e9cca3d5b47c2ebd83c4c2f1cb",
        "created_at": "2026-10-01T09:30:02Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "PUT",
      "remote": "http://orders-a.invalid/",
      "status_class": "5xx",
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": [
      "truncated-response-body"
    ]
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
