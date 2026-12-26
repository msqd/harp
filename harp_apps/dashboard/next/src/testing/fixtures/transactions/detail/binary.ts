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
        "id": 8,
        "transaction_id": "txBinary0000000000000000000",
        "kind": "request",
        "summary": "GET /logo.png HTTP/1.1",
        "headers": "76ba933b2d3a664470052eaba53b244df7396716",
        "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
        "created_at": "2026-10-01T12:15:00Z"
      },
      {
        "id": 9,
        "transaction_id": "txBinary0000000000000000000",
        "kind": "forwarded-request",
        "summary": "GET /logo.png HTTP/1.1",
        "headers": "e72329284fbc52a946c4b18a62873f543c07fb61",
        "created_at": "2026-10-01T12:15:00.001000Z"
      },
      {
        "id": 10,
        "transaction_id": "txBinary0000000000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "f86ae29ccab4195e96a6c4450af61d5017b917a6",
        "body": "c6fecedf92d7a0fe685b2e36b3c786136f79c63b",
        "created_at": "2026-10-01T12:15:00.250000Z"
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
