// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txSkipRequest00000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "ttfb": 90.0,
    "id": "txSkipRequest00000000000000",
    "type": "http",
    "endpoint": "orders",
    "started_at": "2026-09-24T11:26:00Z",
    "finished_at": "2026-09-24T11:26:00.125000Z",
    "elapsed": 125.0,
    "tpdex": 98,
    "messages": [
      {
        "id": 40,
        "transaction_id": "txSkipRequest00000000000000",
        "kind": "response",
        "summary": "HTTP/1.1 200 OK",
        "headers": "87b853a4258addb79ca050550cb1c060d26fcde6",
        "body": "6bcf562b888ffb6de1cb5b8072ca04437a465be2",
        "created_at": "2026-09-24T11:26:00.125000Z"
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
      "skip-request-storage"
    ]
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
