// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txAbandoned0000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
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
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
