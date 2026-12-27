// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?method=POST"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [
      {
        "ttfb": 90.5,
        "id": "txSuccess000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-10-01T12:25:00Z",
        "finished_at": "2026-10-01T12:25:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 3,
            "transaction_id": "txSuccess000000000000000000",
            "kind": "request",
            "summary": "POST /orders HTTP/1.1",
            "headers": "8fa80e191946755f53dd09d33875edbbc921447d",
            "body": "2af1143a51d37c349948fe9465418016a37f02aa",
            "created_at": "2026-10-01T12:25:00Z"
          },
          {
            "id": 4,
            "transaction_id": "txSuccess000000000000000000",
            "kind": "forwarded-request",
            "summary": "POST /orders HTTP/1.1",
            "headers": "56a1f6fc5feee159bf0878d82e0b48dc94156e1c",
            "created_at": "2026-10-01T12:25:00.001000Z"
          },
          {
            "id": 5,
            "transaction_id": "txSuccess000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 201 Created",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-10-01T12:25:00.125000Z"
          }
        ],
        "tags": {
          "env": "staging",
          "team": "billing"
        },
        "extras": {
          "method": "POST",
          "remote": "http://orders-a.invalid/",
          "status_class": "2xx",
          "cached": false,
          "no_cache": false,
          "flags": [
            "favorite"
          ]
        },
        "markers": []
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
      },
      {
        "ttfb": 90.0,
        "id": "txTruncatedRequest000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-24T11:27:00Z",
        "finished_at": "2026-09-24T11:27:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 37,
            "transaction_id": "txTruncatedRequest000000000",
            "kind": "request",
            "summary": "POST /orders/truncatedrequest HTTP/1.1",
            "headers": "bb8bdf77194873077b886c0f8f7c9807d1a9ea31",
            "body": "d2a451bc29fee2efa30a4275f8375d4818566bd3",
            "created_at": "2026-09-24T11:27:00Z"
          },
          {
            "id": 38,
            "transaction_id": "txTruncatedRequest000000000",
            "kind": "forwarded-request",
            "summary": "POST /orders/truncatedrequest HTTP/1.1",
            "headers": "3e788d71be7159d3ea3862beef11d30ebfd89284",
            "created_at": "2026-09-24T11:27:00.001000Z"
          },
          {
            "id": 39,
            "transaction_id": "txTruncatedRequest000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-24T11:27:00.125000Z"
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
          "truncated-request-body"
        ]
      },
      {
        "ttfb": 90.0,
        "id": "txSkipBodies000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-24T11:24:00Z",
        "finished_at": "2026-09-24T11:24:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 43,
            "transaction_id": "txSkipBodies000000000000000",
            "kind": "request",
            "summary": "POST /orders/skipbodies HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-09-24T11:24:00Z"
          },
          {
            "id": 44,
            "transaction_id": "txSkipBodies000000000000000",
            "kind": "forwarded-request",
            "summary": "POST /orders/skipbodies HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-24T11:24:00.001000Z"
          },
          {
            "id": 45,
            "transaction_id": "txSkipBodies000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "created_at": "2026-09-24T11:24:00.125000Z"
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
          "skip-request-body-storage",
          "skip-response-body-storage"
        ]
      },
      {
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
      },
      {
        "ttfb": 90.0,
        "id": "txShedBodies000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-24T11:22:00Z",
        "finished_at": "2026-09-24T11:22:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 49,
            "transaction_id": "txShedBodies000000000000000",
            "kind": "request",
            "summary": "POST /orders/shedbodies HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-09-24T11:22:00Z"
          },
          {
            "id": 50,
            "transaction_id": "txShedBodies000000000000000",
            "kind": "forwarded-request",
            "summary": "POST /orders/shedbodies HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-24T11:22:00.001000Z"
          },
          {
            "id": 51,
            "transaction_id": "txShedBodies000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "created_at": "2026-09-24T11:22:00.125000Z"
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
          "shed-bodies"
        ]
      },
      {
        "ttfb": 90.0,
        "id": "txShedMessages0000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-24T11:21:00Z",
        "finished_at": "2026-09-24T11:21:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [],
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
          "shed-messages"
        ]
      },
      {
        "ttfb": 4.0,
        "id": "txOverBudget000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-24T11:18:00Z",
        "finished_at": "2026-09-24T11:18:00.004000Z",
        "elapsed": 4.0,
        "tpdex": 0,
        "messages": [
          {
            "id": 58,
            "transaction_id": "txOverBudget000000000000000",
            "kind": "error",
            "summary": "Request body over memory budget",
            "headers": "e16aaad8ef3406ba55f2c90748d15fcbb6cdd66a",
            "body": "511f081fd3756f36d319231855b549c085249c00",
            "created_at": "2026-09-24T11:18:00Z"
          },
          {
            "id": 59,
            "transaction_id": "txOverBudget000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 503 Service Unavailable",
            "headers": "1f8c56b7c90c57daabe8c97df6d5ac6012a93ed9",
            "body": "75b21ab782051a162c71eb7daa21d6e6359b0d2c",
            "created_at": "2026-09-24T11:18:00.001000Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "POST",
          "remote": null,
          "status_class": "ERR",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": [
          "over-budget-request-body"
        ]
      }
    ],
    "pages": 1,
    "total": 8,
    "inProgress": 0,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
