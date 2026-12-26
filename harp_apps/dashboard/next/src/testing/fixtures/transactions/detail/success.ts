// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txSuccess000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 90.5,
    "id": "txSuccess000000000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-10-01T12:25:00Z",
    "finished_at": "2026-10-01T12:25:00.125000Z",
    "elapsed": 125.0,
    "tpdex": 98,
    "messages": [
      {
        "id": 1,
        "transaction_id": "txSuccess000000000000000000",
        "kind": "request",
        "summary": "POST /orders HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "body": "2af1143a51d37c349948fe9465418016a37f02aa",
        "created_at": "2026-10-01T12:25:00Z"
      },
      {
        "id": 2,
        "transaction_id": "txSuccess000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 201 Created",
        "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
        "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
        "created_at": "2026-10-01T12:25:00.125000Z"
      }
    ],
    "tags": {
      "env": "staging",
      "team": "billing"
    },
    "extras": {
      "method": "POST",
      "remote": "http://orders-a.invalid/",
      "status_class": "2xx",
      "cached": false,
      "no_cache": false,
      "flags": [
        "favorite"
      ]
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
