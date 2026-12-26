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
        "id": 9,
        "transaction_id": "txHttp5xx000000000000000000",
        "kind": "request",
        "summary": "PUT /orders/1 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "created_at": "2026-10-01T09:30:00Z"
      },
      {
        "id": 10,
        "transaction_id": "txHttp5xx000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 503 Service Unavailable",
        "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
        "created_at": "2026-10-01T09:30:00.125000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "PUT",
      "remote": "http://orders-b.invalid/",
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
