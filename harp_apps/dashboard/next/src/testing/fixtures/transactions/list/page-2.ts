// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?page=2"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [
      {
        "ttfb": 90.0,
        "id": "txOlder30000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:00:00Z",
        "finished_at": "2026-09-23T12:00:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 118,
            "transaction_id": "txOlder30000000000000000000",
            "kind": "request",
            "summary": "GET /orders/40 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:00:00Z"
          },
          {
            "id": 119,
            "transaction_id": "txOlder30000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/40 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:00:00.001000Z"
          },
          {
            "id": 120,
            "transaction_id": "txOlder30000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:00:00.125000Z"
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
        "markers": []
      },
      {
        "ttfb": 90.0,
        "id": "txOlder31000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T11:59:00Z",
        "finished_at": "2026-09-23T11:59:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 121,
            "transaction_id": "txOlder31000000000000000000",
            "kind": "request",
            "summary": "GET /orders/41 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T11:59:00Z"
          },
          {
            "id": 122,
            "transaction_id": "txOlder31000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/41 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T11:59:00.001000Z"
          },
          {
            "id": 123,
            "transaction_id": "txOlder31000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T11:59:00.125000Z"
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
        "markers": []
      },
      {
        "ttfb": 90.0,
        "id": "txOlder32000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T11:58:00Z",
        "finished_at": "2026-09-23T11:58:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 124,
            "transaction_id": "txOlder32000000000000000000",
            "kind": "request",
            "summary": "GET /orders/42 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T11:58:00Z"
          },
          {
            "id": 125,
            "transaction_id": "txOlder32000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/42 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T11:58:00.001000Z"
          },
          {
            "id": 126,
            "transaction_id": "txOlder32000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T11:58:00.125000Z"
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
        "markers": []
      },
      {
        "ttfb": 90.0,
        "id": "txOlder33000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T11:57:00Z",
        "finished_at": "2026-09-23T11:57:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 127,
            "transaction_id": "txOlder33000000000000000000",
            "kind": "request",
            "summary": "GET /orders/43 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T11:57:00Z"
          },
          {
            "id": 128,
            "transaction_id": "txOlder33000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/43 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T11:57:00.001000Z"
          },
          {
            "id": 129,
            "transaction_id": "txOlder33000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T11:57:00.125000Z"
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
        "markers": []
      },
      {
        "ttfb": 90.0,
        "id": "txOlder34000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T11:56:00Z",
        "finished_at": "2026-09-23T11:56:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 130,
            "transaction_id": "txOlder34000000000000000000",
            "kind": "request",
            "summary": "GET /orders/44 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T11:56:00Z"
          },
          {
            "id": 131,
            "transaction_id": "txOlder34000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/44 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T11:56:00.001000Z"
          },
          {
            "id": 132,
            "transaction_id": "txOlder34000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T11:56:00.125000Z"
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
        "markers": []
      }
    ],
    "pages": 2,
    "total": 45,
    "inProgress": 1,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
