// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?from=2026-09-30T12%3A30%3A00Z"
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
            "id": 6,
            "transaction_id": "txCached0000000000000000000",
            "kind": "request",
            "summary": "GET /?q=th%C3%A9 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-10-01T12:20:00Z"
          },
          {
            "id": 7,
            "transaction_id": "txCached0000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "cf816ec5f32bc30d5b3c0c90d40b23b93ee804d5",
            "body": "e0a0e35108876058e7f8a8b90ef47f4ba7edb2c3",
            "created_at": "2026-10-01T12:20:00.002000Z"
          }
        ],
        "tags": {
          "env": "production"
        },
        "extras": {
          "method": "GET",
          "remote": "https://search.invalid/",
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
            "headers": "8dbfd1c094cc8a29e31ea3c181de023125a21ef3",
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
      },
      {
        "ttfb": 90.0,
        "id": "txLong000000000000000000000",
        "type": "http",
        "endpoint": "customer-notification-prefs-eu-1",
        "started_at": "2026-10-01T12:10:00Z",
        "finished_at": "2026-10-01T12:10:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 25,
            "transaction_id": "txLong000000000000000000000",
            "kind": "request",
            "summary": "GET /v1/organizations/org_7f3a9c2e/customers/cus_51d8b0a4/notification-preferences/channels/email/channels/email/channels/email/channels/email/channels/email/channels/email/channels/email/channels/email HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-10-01T12:10:00Z"
          },
          {
            "id": 26,
            "transaction_id": "txLong000000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /v1/organizations/org_7f3a9c2e/customers/cus_51d8b0a4/notification-preferences/channels/email/channels/email/channels/email/channels/email/channels/email/channels/email/channels/email/channels/email HTTP/1.1",
            "headers": "2f646acc9fd2b5622dfec8ff66f6828dd7d29c7f",
            "created_at": "2026-10-01T12:10:00.001000Z"
          },
          {
            "id": 27,
            "transaction_id": "txLong000000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-10-01T12:10:00.125000Z"
          }
        ],
        "tags": {
          "release-candidate": "2026.10.01-canary.eu-west-1.blue+build.4f0c1d9e8b7a6f5e4d3c2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a2f1e0d"
        },
        "extras": {
          "method": "GET",
          "remote": "http://notification-preferences.invalid/",
          "status_class": "2xx",
          "cached": false,
          "no_cache": false,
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
            "id": 11,
            "transaction_id": "txHttp4xx000000000000000000",
            "kind": "request",
            "summary": "GET /orders/404 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-10-01T11:30:00Z"
          },
          {
            "id": 12,
            "transaction_id": "txHttp4xx000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/404 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-10-01T11:30:00.001000Z"
          },
          {
            "id": 13,
            "transaction_id": "txHttp4xx000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 404 Not Found",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "c17f60eac8c686e9cca3d5b47c2ebd83c4c2f1cb",
            "created_at": "2026-10-01T11:30:00.500000Z"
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
        "messages": [
          {
            "id": 14,
            "transaction_id": "txAbandoned0000000000000000",
            "kind": "request",
            "summary": "DELETE /orders/3 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-10-01T10:30:00Z"
          },
          {
            "id": 15,
            "transaction_id": "txAbandoned0000000000000000",
            "kind": "forwarded-request",
            "summary": "DELETE /orders/3 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-10-01T10:30:00.001000Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "DELETE",
          "remote": "http://orders-a.invalid/",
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
            "id": 16,
            "transaction_id": "txHttp5xx000000000000000000",
            "kind": "request",
            "summary": "PUT /orders/1 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-10-01T09:30:00Z"
          },
          {
            "id": 17,
            "transaction_id": "txHttp5xx000000000000000000",
            "kind": "forwarded-request",
            "summary": "PUT /orders/1 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-10-01T09:30:00.001000Z"
          },
          {
            "id": 18,
            "transaction_id": "txHttp5xx000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 503 Service Unavailable",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "c17f60eac8c686e9cca3d5b47c2ebd83c4c2f1cb",
            "created_at": "2026-10-01T09:30:02Z"
          }
        ],
        "tags": {},
        "extras": {
          "method": "PUT",
          "remote": "http://orders-a.invalid/",
          "status_class": "5xx",
          "cached": false,
          "no_cache": false,
          "flags": []
        },
        "markers": []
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
    ],
    "pages": 1,
    "total": 8,
    "inProgress": 1,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
