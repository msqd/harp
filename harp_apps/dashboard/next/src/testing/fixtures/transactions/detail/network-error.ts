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
        "id": 19,
        "transaction_id": "txNetworkError0000000000000",
        "kind": "request",
        "summary": "GET /?q=down HTTP/1.1",
        "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
        "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
        "created_at": "2026-10-01T08:30:00Z"
      },
      {
        "id": 20,
        "transaction_id": "txNetworkError0000000000000",
        "kind": "forwarded-request",
        "summary": "GET /?q=down HTTP/1.1",
        "headers": "de5462276aa0adc79cab13a10e3737e000e2c1a5",
        "created_at": "2026-10-01T08:30:00.001000Z"
      },
      {
        "id": 21,
        "transaction_id": "txNetworkError0000000000000",
        "kind": "error",
        "summary": "Unavailable",
        "headers": "e16aaad8ef3406ba55f2c90748d15fcbb6cdd66a",
        "body": "bc8a1cfbe62cd0a76685d757ff2c56ecb3a4fd7e",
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
