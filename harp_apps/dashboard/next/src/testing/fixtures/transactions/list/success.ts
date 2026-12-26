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
            "id": 1,
            "transaction_id": "txSuccess000000000000000000",
            "kind": "request",
            "summary": "POST /orders HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "2af1143a51d37c349948fe9465418016a37f02aa",
            "created_at": "2026-10-01T12:25:00Z"
          },
          {
            "id": 2,
            "transaction_id": "txSuccess000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 201 Created",
            "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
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
      },
      {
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
            "id": 5,
            "transaction_id": "txBinary0000000000000000000",
            "kind": "request",
            "summary": "GET /logo.png HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-10-01T12:15:00Z"
          },
          {
            "id": 6,
            "transaction_id": "txBinary0000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "fab0d4368a1db5e4ce89e3442b3990cadc58f95c",
            "body": "c6fecedf92d7a0fe685b2e36b3c786136f79c63b",
            "created_at": "2026-10-01T12:15:00.125000Z"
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
      },
      {
        "ttfb": 400.0,
        "id": "txHttp4xx000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-10-01T11:30:00Z",
        "finished_at": "2026-10-01T11:30:00.500000Z",
        "elapsed": 500.0,
        "tpdex": 60,
        "messages": [
          {
            "id": 7,
            "transaction_id": "txHttp4xx000000000000000000",
            "kind": "request",
            "summary": "GET /orders/404 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-10-01T11:30:00Z"
          },
          {
            "id": 8,
            "transaction_id": "txHttp4xx000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 404 Not Found",
            "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
            "body": "c17f60eac8c686e9cca3d5b47c2ebd83c4c2f1cb",
            "created_at": "2026-10-01T11:30:00.125000Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "GET",
          "remote": "http://orders-a.invalid/",
          "status_class": "4xx",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": []
      },
      {
        "ttfb": null,
        "id": "txAbandoned0000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-10-01T10:30:00Z",
        "messages": [],
        "tags": {},
        "extras": {
          "method": "DELETE",
          "remote": null,
          "status_class": null,
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": [
          "abandoned"
        ]
      },
      {
        "ttfb": 1500.0,
        "id": "txHttp5xx000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-10-01T09:30:00Z",
        "finished_at": "2026-10-01T09:30:02Z",
        "elapsed": 2000.0,
        "tpdex": 20,
        "messages": [
          {
            "id": 9,
            "transaction_id": "txHttp5xx000000000000000000",
            "kind": "request",
            "summary": "PUT /orders/1 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-10-01T09:30:00Z"
          },
          {
            "id": 10,
            "transaction_id": "txHttp5xx000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 503 Service Unavailable",
            "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
            "created_at": "2026-10-01T09:30:00.125000Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "PUT",
          "remote": "http://orders-b.invalid/",
          "status_class": "5xx",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": [
          "truncated-response-body"
        ]
      },
      {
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
            "id": 11,
            "transaction_id": "txNetworkError0000000000000",
            "kind": "request",
            "summary": "GET /?q=down HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-10-01T08:30:00Z"
          },
          {
            "id": 12,
            "transaction_id": "txNetworkError0000000000000",
            "kind": "error",
            "summary": "Remote server is unreachable",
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
      },
      {
        "ttfb": null,
        "id": "txMissingBlob00000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-30T10:30:00Z",
        "finished_at": "2026-09-30T10:30:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 13,
            "transaction_id": "txMissingBlob00000000000000",
            "kind": "request",
            "summary": "GET /orders/2 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "created_at": "2026-09-30T10:30:00Z"
          },
          {
            "id": 14,
            "transaction_id": "txMissingBlob00000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "945b278abb6a9317d582e4516836c38847afbb2a",
            "body": "0000000000000000000000000000000000000000",
            "created_at": "2026-09-30T10:30:00.125000Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "GET",
          "remote": null,
          "status_class": "2xx",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": []
      },
      {
        "ttfb": null,
        "id": "txNoEndpoint000000000000000",
        "type": "http",
        "started_at": "2026-09-28T12:30:00Z",
        "finished_at": "2026-09-28T12:30:00.064000Z",
        "elapsed": 64.0,
        "messages": [],
        "tags": {},
        "extras": {
          "method": "PATCH",
          "remote": null,
          "status_class": "2xx",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": []
      }
    ],
    "pages": 1,
    "total": 9,
    "inProgress": 1,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
