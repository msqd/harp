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
            "headers": "f86ae29ccab4195e96a6c4450af61d5017b917a6",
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
            "id": 22,
            "transaction_id": "txMissingBlob00000000000000",
            "kind": "request",
            "summary": "GET /orders/2 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-30T10:30:00Z"
          },
          {
            "id": 23,
            "transaction_id": "txMissingBlob00000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/2 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-30T10:30:00.001000Z"
          },
          {
            "id": 24,
            "transaction_id": "txMissingBlob00000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "0000000000000000000000000000000000000000",
            "created_at": "2026-09-30T10:30:00.125000Z"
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
      },
      {
        "ttfb": 90.0,
        "id": "txOlder00000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:30:00Z",
        "finished_at": "2026-09-23T12:30:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 28,
            "transaction_id": "txOlder00000000000000000000",
            "kind": "request",
            "summary": "GET /orders/10 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:30:00Z"
          },
          {
            "id": 29,
            "transaction_id": "txOlder00000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/10 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:30:00.001000Z"
          },
          {
            "id": 30,
            "transaction_id": "txOlder00000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:30:00.125000Z"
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
        "id": "txOlder01000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:29:00Z",
        "finished_at": "2026-09-23T12:29:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 31,
            "transaction_id": "txOlder01000000000000000000",
            "kind": "request",
            "summary": "GET /orders/11 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:29:00Z"
          },
          {
            "id": 32,
            "transaction_id": "txOlder01000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/11 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:29:00.001000Z"
          },
          {
            "id": 33,
            "transaction_id": "txOlder01000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:29:00.125000Z"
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
        "id": "txOlder02000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:28:00Z",
        "finished_at": "2026-09-23T12:28:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 34,
            "transaction_id": "txOlder02000000000000000000",
            "kind": "request",
            "summary": "GET /orders/12 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:28:00Z"
          },
          {
            "id": 35,
            "transaction_id": "txOlder02000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/12 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:28:00.001000Z"
          },
          {
            "id": 36,
            "transaction_id": "txOlder02000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:28:00.125000Z"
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
        "id": "txOlder03000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:27:00Z",
        "finished_at": "2026-09-23T12:27:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 37,
            "transaction_id": "txOlder03000000000000000000",
            "kind": "request",
            "summary": "GET /orders/13 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:27:00Z"
          },
          {
            "id": 38,
            "transaction_id": "txOlder03000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/13 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:27:00.001000Z"
          },
          {
            "id": 39,
            "transaction_id": "txOlder03000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:27:00.125000Z"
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
        "id": "txOlder04000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:26:00Z",
        "finished_at": "2026-09-23T12:26:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 40,
            "transaction_id": "txOlder04000000000000000000",
            "kind": "request",
            "summary": "GET /orders/14 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:26:00Z"
          },
          {
            "id": 41,
            "transaction_id": "txOlder04000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/14 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:26:00.001000Z"
          },
          {
            "id": 42,
            "transaction_id": "txOlder04000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:26:00.125000Z"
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
        "id": "txOlder05000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:25:00Z",
        "finished_at": "2026-09-23T12:25:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 43,
            "transaction_id": "txOlder05000000000000000000",
            "kind": "request",
            "summary": "GET /orders/15 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:25:00Z"
          },
          {
            "id": 44,
            "transaction_id": "txOlder05000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/15 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:25:00.001000Z"
          },
          {
            "id": 45,
            "transaction_id": "txOlder05000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:25:00.125000Z"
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
        "id": "txOlder06000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:24:00Z",
        "finished_at": "2026-09-23T12:24:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 46,
            "transaction_id": "txOlder06000000000000000000",
            "kind": "request",
            "summary": "GET /orders/16 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:24:00Z"
          },
          {
            "id": 47,
            "transaction_id": "txOlder06000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/16 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:24:00.001000Z"
          },
          {
            "id": 48,
            "transaction_id": "txOlder06000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:24:00.125000Z"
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
        "id": "txOlder07000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:23:00Z",
        "finished_at": "2026-09-23T12:23:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 49,
            "transaction_id": "txOlder07000000000000000000",
            "kind": "request",
            "summary": "GET /orders/17 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:23:00Z"
          },
          {
            "id": 50,
            "transaction_id": "txOlder07000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/17 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:23:00.001000Z"
          },
          {
            "id": 51,
            "transaction_id": "txOlder07000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:23:00.125000Z"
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
        "id": "txOlder08000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:22:00Z",
        "finished_at": "2026-09-23T12:22:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 52,
            "transaction_id": "txOlder08000000000000000000",
            "kind": "request",
            "summary": "GET /orders/18 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:22:00Z"
          },
          {
            "id": 53,
            "transaction_id": "txOlder08000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/18 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:22:00.001000Z"
          },
          {
            "id": 54,
            "transaction_id": "txOlder08000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:22:00.125000Z"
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
        "id": "txOlder09000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:21:00Z",
        "finished_at": "2026-09-23T12:21:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 55,
            "transaction_id": "txOlder09000000000000000000",
            "kind": "request",
            "summary": "GET /orders/19 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:21:00Z"
          },
          {
            "id": 56,
            "transaction_id": "txOlder09000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/19 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:21:00.001000Z"
          },
          {
            "id": 57,
            "transaction_id": "txOlder09000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:21:00.125000Z"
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
        "id": "txOlder10000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:20:00Z",
        "finished_at": "2026-09-23T12:20:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 58,
            "transaction_id": "txOlder10000000000000000000",
            "kind": "request",
            "summary": "GET /orders/20 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:20:00Z"
          },
          {
            "id": 59,
            "transaction_id": "txOlder10000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/20 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:20:00.001000Z"
          },
          {
            "id": 60,
            "transaction_id": "txOlder10000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:20:00.125000Z"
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
        "id": "txOlder11000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:19:00Z",
        "finished_at": "2026-09-23T12:19:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 61,
            "transaction_id": "txOlder11000000000000000000",
            "kind": "request",
            "summary": "GET /orders/21 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:19:00Z"
          },
          {
            "id": 62,
            "transaction_id": "txOlder11000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/21 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:19:00.001000Z"
          },
          {
            "id": 63,
            "transaction_id": "txOlder11000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:19:00.125000Z"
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
        "id": "txOlder12000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:18:00Z",
        "finished_at": "2026-09-23T12:18:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 64,
            "transaction_id": "txOlder12000000000000000000",
            "kind": "request",
            "summary": "GET /orders/22 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:18:00Z"
          },
          {
            "id": 65,
            "transaction_id": "txOlder12000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/22 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:18:00.001000Z"
          },
          {
            "id": 66,
            "transaction_id": "txOlder12000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:18:00.125000Z"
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
        "id": "txOlder13000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:17:00Z",
        "finished_at": "2026-09-23T12:17:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 67,
            "transaction_id": "txOlder13000000000000000000",
            "kind": "request",
            "summary": "GET /orders/23 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:17:00Z"
          },
          {
            "id": 68,
            "transaction_id": "txOlder13000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/23 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:17:00.001000Z"
          },
          {
            "id": 69,
            "transaction_id": "txOlder13000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:17:00.125000Z"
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
        "id": "txOlder14000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:16:00Z",
        "finished_at": "2026-09-23T12:16:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 70,
            "transaction_id": "txOlder14000000000000000000",
            "kind": "request",
            "summary": "GET /orders/24 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:16:00Z"
          },
          {
            "id": 71,
            "transaction_id": "txOlder14000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/24 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:16:00.001000Z"
          },
          {
            "id": 72,
            "transaction_id": "txOlder14000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:16:00.125000Z"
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
        "id": "txOlder15000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:15:00Z",
        "finished_at": "2026-09-23T12:15:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 73,
            "transaction_id": "txOlder15000000000000000000",
            "kind": "request",
            "summary": "GET /orders/25 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:15:00Z"
          },
          {
            "id": 74,
            "transaction_id": "txOlder15000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/25 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:15:00.001000Z"
          },
          {
            "id": 75,
            "transaction_id": "txOlder15000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:15:00.125000Z"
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
        "id": "txOlder16000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:14:00Z",
        "finished_at": "2026-09-23T12:14:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 76,
            "transaction_id": "txOlder16000000000000000000",
            "kind": "request",
            "summary": "GET /orders/26 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:14:00Z"
          },
          {
            "id": 77,
            "transaction_id": "txOlder16000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/26 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:14:00.001000Z"
          },
          {
            "id": 78,
            "transaction_id": "txOlder16000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:14:00.125000Z"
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
        "id": "txOlder17000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:13:00Z",
        "finished_at": "2026-09-23T12:13:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 79,
            "transaction_id": "txOlder17000000000000000000",
            "kind": "request",
            "summary": "GET /orders/27 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:13:00Z"
          },
          {
            "id": 80,
            "transaction_id": "txOlder17000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/27 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:13:00.001000Z"
          },
          {
            "id": 81,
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
            "id": 82,
            "transaction_id": "txOlder18000000000000000000",
            "kind": "request",
            "summary": "GET /orders/28 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:12:00Z"
          },
          {
            "id": 83,
            "transaction_id": "txOlder18000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/28 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:12:00.001000Z"
          },
          {
            "id": 84,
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
            "id": 85,
            "transaction_id": "txOlder19000000000000000000",
            "kind": "request",
            "summary": "GET /orders/29 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:11:00Z"
          },
          {
            "id": 86,
            "transaction_id": "txOlder19000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/29 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:11:00.001000Z"
          },
          {
            "id": 87,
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
            "id": 88,
            "transaction_id": "txOlder20000000000000000000",
            "kind": "request",
            "summary": "GET /orders/30 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:10:00Z"
          },
          {
            "id": 89,
            "transaction_id": "txOlder20000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/30 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:10:00.001000Z"
          },
          {
            "id": 90,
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
            "id": 91,
            "transaction_id": "txOlder21000000000000000000",
            "kind": "request",
            "summary": "GET /orders/31 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:09:00Z"
          },
          {
            "id": 92,
            "transaction_id": "txOlder21000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/31 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:09:00.001000Z"
          },
          {
            "id": 93,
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
      },
      {
        "ttfb": 90.0,
        "id": "txOlder22000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:08:00Z",
        "finished_at": "2026-09-23T12:08:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 94,
            "transaction_id": "txOlder22000000000000000000",
            "kind": "request",
            "summary": "GET /orders/32 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:08:00Z"
          },
          {
            "id": 95,
            "transaction_id": "txOlder22000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/32 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:08:00.001000Z"
          },
          {
            "id": 96,
            "transaction_id": "txOlder22000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:08:00.125000Z"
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
        "id": "txOlder23000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:07:00Z",
        "finished_at": "2026-09-23T12:07:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 97,
            "transaction_id": "txOlder23000000000000000000",
            "kind": "request",
            "summary": "GET /orders/33 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:07:00Z"
          },
          {
            "id": 98,
            "transaction_id": "txOlder23000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/33 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:07:00.001000Z"
          },
          {
            "id": 99,
            "transaction_id": "txOlder23000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:07:00.125000Z"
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
        "id": "txOlder24000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:06:00Z",
        "finished_at": "2026-09-23T12:06:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 100,
            "transaction_id": "txOlder24000000000000000000",
            "kind": "request",
            "summary": "GET /orders/34 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:06:00Z"
          },
          {
            "id": 101,
            "transaction_id": "txOlder24000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/34 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:06:00.001000Z"
          },
          {
            "id": 102,
            "transaction_id": "txOlder24000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:06:00.125000Z"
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
        "id": "txOlder25000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:05:00Z",
        "finished_at": "2026-09-23T12:05:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 103,
            "transaction_id": "txOlder25000000000000000000",
            "kind": "request",
            "summary": "GET /orders/35 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:05:00Z"
          },
          {
            "id": 104,
            "transaction_id": "txOlder25000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/35 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:05:00.001000Z"
          },
          {
            "id": 105,
            "transaction_id": "txOlder25000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:05:00.125000Z"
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
        "id": "txOlder26000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:04:00Z",
        "finished_at": "2026-09-23T12:04:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 106,
            "transaction_id": "txOlder26000000000000000000",
            "kind": "request",
            "summary": "GET /orders/36 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:04:00Z"
          },
          {
            "id": 107,
            "transaction_id": "txOlder26000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/36 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:04:00.001000Z"
          },
          {
            "id": 108,
            "transaction_id": "txOlder26000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:04:00.125000Z"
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
        "id": "txOlder27000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:03:00Z",
        "finished_at": "2026-09-23T12:03:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 109,
            "transaction_id": "txOlder27000000000000000000",
            "kind": "request",
            "summary": "GET /orders/37 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:03:00Z"
          },
          {
            "id": 110,
            "transaction_id": "txOlder27000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/37 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:03:00.001000Z"
          },
          {
            "id": 111,
            "transaction_id": "txOlder27000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:03:00.125000Z"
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
        "id": "txOlder28000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:02:00Z",
        "finished_at": "2026-09-23T12:02:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 112,
            "transaction_id": "txOlder28000000000000000000",
            "kind": "request",
            "summary": "GET /orders/38 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:02:00Z"
          },
          {
            "id": 113,
            "transaction_id": "txOlder28000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/38 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:02:00.001000Z"
          },
          {
            "id": 114,
            "transaction_id": "txOlder28000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:02:00.125000Z"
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
        "id": "txOlder29000000000000000000",
        "type": "http",
        "endpoint": "orders",
        "started_at": "2026-09-23T12:01:00Z",
        "finished_at": "2026-09-23T12:01:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [
          {
            "id": 115,
            "transaction_id": "txOlder29000000000000000000",
            "kind": "request",
            "summary": "GET /orders/39 HTTP/1.1",
            "headers": "63d1f8ec45c99902b7c3db7fb3cf05b51c47af26",
            "body": "af5570f5a1810b7af78caf4bc70a660f0df51e42",
            "created_at": "2026-09-23T12:01:00Z"
          },
          {
            "id": 116,
            "transaction_id": "txOlder29000000000000000000",
            "kind": "forwarded-request",
            "summary": "GET /orders/39 HTTP/1.1",
            "headers": "f4f77070c8b866ed369a8b59cbcdb87f652d0189",
            "created_at": "2026-09-23T12:01:00.001000Z"
          },
          {
            "id": 117,
            "transaction_id": "txOlder29000000000000000000",
            "kind": "response",
            "summary": "HTTP/1.1 200 OK",
            "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
            "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
            "created_at": "2026-09-23T12:01:00.125000Z"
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
