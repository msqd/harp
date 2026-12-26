// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txNetworkError0000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 8.0,
    "id": "txNetworkError0000000000000",
    "type": "http",
    "endpoint": "search",
    "started_at": "2026-10-01T08:30:00Z",
    "finished_at": "2026-10-01T08:30:00.008000Z",
    "elapsed": 8.0,
    "tpdex": 0,
    "messages": [
      {
        "id": 11,
        "transaction_id": "txNetworkError0000000000000",
        "kind": "request",
        "summary": "GET /?q=down HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "created_at": "2026-10-01T08:30:00Z"
      },
      {
        "id": 12,
        "transaction_id": "txNetworkError0000000000000",
        "kind": "error",
        "summary": "Remote server is unreachable",
        "created_at": "2026-10-01T08:30:00.008000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "GET",
      "remote": "https://search.invalid/",
      "status_class": "ERR",
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
