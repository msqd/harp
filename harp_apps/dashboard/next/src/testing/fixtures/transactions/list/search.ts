// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?search=nostore"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [
      {
        "ttfb": 90.0,
        "id": "txNoStore000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-24T11:30:00Z",
        "finished_at": "2026-09-24T11:30:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 28,
            "transaction_id": "txNoStore000000000000000000",
            "kind": "request",
            "summary": "GET /orders/nostore HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-24T11:30:00Z"
          },
          {
            "id": 29,
            "transaction_id": "txNoStore000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/nostore HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-24T11:30:00.001000Z"
          },
          {
            "id": 30,
            "transaction_id": "txNoStore000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "created_at": "2026-09-24T11:30:00.125000Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "GET",
          "remote": "http://orders-a.invalid/",
          "status_class": "2xx",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": [
          "no-store-response"
        ]
      },
      {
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
    ],
    "pages": 1,
    "total": 2,
    "inProgress": 0,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
