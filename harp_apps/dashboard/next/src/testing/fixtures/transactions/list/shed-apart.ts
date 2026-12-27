// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [
      {
        "ttfb": 90.0,
        "id": "txShedResponse0000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-10-01T12:25:00Z",
        "finished_at": "2026-10-01T12:25:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 1,
            "transaction_id": "txShedResponse0000000000000",
            "kind": "request",
            "summary": "GET /orders HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-10-01T12:25:00Z"
          },
          {
            "id": 2,
            "transaction_id": "txShedResponse0000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-10-01T12:25:00.001000Z"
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
          "shed-messages"
        ]
      },
      {
        "ttfb": 90.0,
        "id": "txShedRequest00000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-10-01T12:24:00Z",
        "finished_at": "2026-10-01T12:24:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 3,
            "transaction_id": "txShedRequest00000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-10-01T12:24:00.125000Z"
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
          "shed-messages"
        ]
      }
    ],
    "pages": 1,
    "total": 2,
    "inProgress": 0,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
