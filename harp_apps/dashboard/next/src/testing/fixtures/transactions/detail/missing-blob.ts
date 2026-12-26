// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txMissingBlob00000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": null,
    "id": "txMissingBlob00000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-09-30T10:30:00Z",
    "finished_at": "2026-09-30T10:30:00.125000Z",
    "elapsed": 125.0,
    "tpdex": 98,
    "messages": [
      {
        "id": 13,
        "transaction_id": "txMissingBlob00000000000000",
        "kind": "request",
        "summary": "GET /orders/2 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "created_at": "2026-09-30T10:30:00Z"
      },
      {
        "id": 14,
        "transaction_id": "txMissingBlob00000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
        "body": "0000000000000000000000000000000000000000",
        "created_at": "2026-09-30T10:30:00.125000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "GET",
      "remote": null,
      "status_class": "2xx",
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
