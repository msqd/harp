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
        "id": "txOlder17000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:13:00Z",
        "finished_at": "2026-09-23T12:13:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 111,
            "transaction_id": "txOlder17000000000000000000",
            "kind": "request",
            "summary": "GET /orders/27 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:13:00Z"
          },
          {
            "id": 112,
            "transaction_id": "txOlder17000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/27 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:13:00.001000Z"
          },
          {
            "id": 113,
            "transaction_id": "txOlder17000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:13:00.125000Z"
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
        "id": "txOlder18000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:12:00Z",
        "finished_at": "2026-09-23T12:12:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 114,
            "transaction_id": "txOlder18000000000000000000",
            "kind": "request",
            "summary": "GET /orders/28 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:12:00Z"
          },
          {
            "id": 115,
            "transaction_id": "txOlder18000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/28 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:12:00.001000Z"
          },
          {
            "id": 116,
            "transaction_id": "txOlder18000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:12:00.125000Z"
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
        "id": "txOlder19000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:11:00Z",
        "finished_at": "2026-09-23T12:11:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 117,
            "transaction_id": "txOlder19000000000000000000",
            "kind": "request",
            "summary": "GET /orders/29 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:11:00Z"
          },
          {
            "id": 118,
            "transaction_id": "txOlder19000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/29 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:11:00.001000Z"
          },
          {
            "id": 119,
            "transaction_id": "txOlder19000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:11:00.125000Z"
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
        "id": "txOlder20000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:10:00Z",
        "finished_at": "2026-09-23T12:10:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 120,
            "transaction_id": "txOlder20000000000000000000",
            "kind": "request",
            "summary": "GET /orders/30 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:10:00Z"
          },
          {
            "id": 121,
            "transaction_id": "txOlder20000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/30 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:10:00.001000Z"
          },
          {
            "id": 122,
            "transaction_id": "txOlder20000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:10:00.125000Z"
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
        "id": "txOlder21000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:09:00Z",
        "finished_at": "2026-09-23T12:09:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 123,
            "transaction_id": "txOlder21000000000000000000",
            "kind": "request",
            "summary": "GET /orders/31 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:09:00Z"
          },
          {
            "id": 124,
            "transaction_id": "txOlder21000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/31 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:09:00.001000Z"
          },
          {
            "id": 125,
            "transaction_id": "txOlder21000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:09:00.125000Z"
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
