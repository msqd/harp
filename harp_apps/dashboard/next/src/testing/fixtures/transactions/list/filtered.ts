// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?endpoint=orders&method=POST&method=PUT&status=2xx&tag=env%3Astaging&tpdexmin=93"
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
      }
    ],
    "pages": 1,
    "total": 1,
    "inProgress": 0,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
