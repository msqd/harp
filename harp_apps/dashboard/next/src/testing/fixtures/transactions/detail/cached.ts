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
        "id": 3,
        "transaction_id": "txCached0000000000000000000",
        "kind": "request",
        "summary": "GET /?q=th%C3%A9 HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "created_at": "2026-10-01T12:20:00Z"
      },
      {
        "id": 4,
        "transaction_id": "txCached0000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "b30e9995e761eb68d94427f91e75f804d47a6a52",
        "body": "e0a0e35108876058e7f8a8b90ef47f4ba7edb2c3",
        "created_at": "2026-10-01T12:20:00.125000Z"
      }
    ],
    "tags": {
      "env": "production"
    },
    "extras": {
      "method": "GET",
      "remote": null,
      "status_class": "2xx",
      "cached": true,
      "no_cache": false,
      "flags": []
    },
    "markers": []
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
