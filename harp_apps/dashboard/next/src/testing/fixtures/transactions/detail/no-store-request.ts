// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txNoStoreRequest00000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 90.0,
    "id": "txNoStoreRequest00000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-09-24T11:29:00Z",
    "finished_at": "2026-09-24T11:29:00.125000Z",
    "elapsed": 125.0,
    "tpdex": 98,
    "messages": [
      {
        "id": 31,
        "transaction_id": "txNoStoreRequest00000000000",
        "kind": "request",
        "summary": "POST /orders/nostorerequest HTTP/1.1",
        "created_at": "2026-09-24T11:29:00Z"
      },
      {
        "id": 32,
        "transaction_id": "txNoStoreRequest00000000000",
        "kind": "forwarded-request",
        "summary": "POST /orders/nostorerequest HTTP/1.1",
        "created_at": "2026-09-24T11:29:00.001000Z"
      },
      {
        "id": 33,
        "transaction_id": "txNoStoreRequest00000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "created_at": "2026-09-24T11:29:00.125000Z"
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
      "no-store-request",
      "no-store-response"
    ]
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
