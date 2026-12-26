// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txShedMessages0000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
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
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
