// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txAbandoned0000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": null,
    "id": "txAbandoned0000000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-10-01T10:30:00Z",
    "messages": [
      {
        "id": 14,
        "transaction_id": "txAbandoned0000000000000000",
        "kind": "request",
        "summary": "DELETE /orders/3 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
        "created_at": "2026-10-01T10:30:00Z"
      },
      {
        "id": 15,
        "transaction_id": "txAbandoned0000000000000000",
        "kind": "forwarded-request",
        "summary": "DELETE /orders/3 HTTP/1.1",
        "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
        "created_at": "2026-10-01T10:30:00.001000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "DELETE",
      "remote": "http://orders-a.invalid/",
      "status_class": null,
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": [
      "abandoned"
    ]
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
