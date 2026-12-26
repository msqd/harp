// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txSkipHeaders00000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 90.0,
    "id": "txSkipHeaders00000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-09-24T11:23:00Z",
    "finished_at": "2026-09-24T11:23:00.125000Z",
    "elapsed": 125.0,
    "tpdex": 98,
    "messages": [
      {
        "id": 46,
        "transaction_id": "txSkipHeaders00000000000000",
        "kind": "request",
        "summary": "POST /orders/skipheaders HTTP/1.1",
        "body": "2af1143a51d37c349948fe9465418016a37f02aa",
        "created_at": "2026-09-24T11:23:00Z"
      },
      {
        "id": 47,
        "transaction_id": "txSkipHeaders00000000000000",
        "kind": "forwarded-request",
        "summary": "POST /orders/skipheaders HTTP/1.1",
        "created_at": "2026-09-24T11:23:00.001000Z"
      },
      {
        "id": 48,
        "transaction_id": "txSkipHeaders00000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
        "created_at": "2026-09-24T11:23:00.125000Z"
      }
    ],
    "tags": {},
    "extras": {
      "method": "POST",
      "remote": "http://orders-a.invalid/",
      "status_class": "2xx",
      "cached": false,
      "no_cache": false,
      "flags": []
    },
    "markers": [
      "skip-request-headers-storage",
      "skip-response-headers-storage"
    ]
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
