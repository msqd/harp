// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txHttp4xx000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 400.0,
    "id": "txHttp4xx000000000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-10-01T11:30:00Z",
    "finished_at": "2026-10-01T11:30:00.500000Z",
    "elapsed": 500.0,
    "tpdex": 60,
    "messages": [
      {
        "id": 7,
        "transaction_id": "txHttp4xx000000000000000000",
        "kind": "request",
        "summary": "GET /orders/404 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "created_at": "2026-10-01T11:30:00Z"
      },
      {
        "id": 8,
        "transaction_id": "txHttp4xx000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 404 Not Found",
        "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
        "body": "c17f60eac8c686e9cca3d5b47c2ebd83c4c2f1cb",
        "created_at": "2026-10-01T11:30:00.125000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "GET",
      "remote": "http://orders-a.invalid/",
      "status_class": "4xx",
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
