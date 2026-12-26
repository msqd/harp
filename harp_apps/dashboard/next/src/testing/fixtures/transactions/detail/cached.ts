// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txCached0000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 1.5,
    "id": "txCached0000000000000000000",
    "type": "http",
    "endpoint": "search",
    "started_at": "2026-10-01T12:20:00Z",
    "finished_at": "2026-10-01T12:20:00.002000Z",
    "elapsed": 2.0,
    "tpdex": 100,
    "messages": [
      {
        "id": 6,
        "transaction_id": "txCached0000000000000000000",
        "kind": "request",
        "summary": "GET /?q=th%C3%A9 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
        "created_at": "2026-10-01T12:20:00Z"
      },
      {
        "id": 7,
        "transaction_id": "txCached0000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "cf816ec5f32bc30d5b3c0c90d40b23b93ee804d5",
        "body": "e0a0e35108876058e7f8a8b90ef47f4ba7edb2c3",
        "created_at": "2026-10-01T12:20:00.002000Z"
      }
    ],
    "tags": {
      "env": "production"
    },
    "extras": {
      "method": "GET",
      "remote": "https://search.invalid/",
      "status_class": "2xx",
      "cached": true,
      "no_cache": false,
      "flags": []
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
