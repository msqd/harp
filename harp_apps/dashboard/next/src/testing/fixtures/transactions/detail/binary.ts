// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txBinary0000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 200.0,
    "id": "txBinary0000000000000000000",
    "type": "http",
    "endpoint": "search",
    "started_at": "2026-10-01T12:15:00Z",
    "finished_at": "2026-10-01T12:15:00.250000Z",
    "elapsed": 250.0,
    "tpdex": 94,
    "messages": [
      {
        "id": 5,
        "transaction_id": "txBinary0000000000000000000",
        "kind": "request",
        "summary": "GET /logo.png HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "created_at": "2026-10-01T12:15:00Z"
      },
      {
        "id": 6,
        "transaction_id": "txBinary0000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "fab0d4368a1db5e4ce89e3442b3990cadc58f95c",
        "body": "c6fecedf92d7a0fe685b2e36b3c786136f79c63b",
        "created_at": "2026-10-01T12:15:00.125000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "GET",
      "remote": "https://search.invalid/",
      "status_class": "2xx",
      "cached": false,
      "no_cache": true,
      "flags": []
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
