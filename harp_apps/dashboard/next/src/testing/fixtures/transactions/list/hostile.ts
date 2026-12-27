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
        "ttfb": null,
        "id": "txHostile000000000000000000",
        "type": "http",
        "endpoint": "<script>alert(1)</script>",
        "started_at": "2026-10-01T12:25:00Z",
        "finished_at": "2026-10-01T12:25:00.125000Z",
        "elapsed": 125.0,
        "tpdex": 98,
        "messages": [],
        "tags": {
          "bidi": "invoice\u202efdp.exe",
          "callback": "http://host:80/a,b?c=d&e=f",
          "control": "a\u0007b\nc",
          "empty": "",
          "long": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
          "<b>markup</b>": "<img src=x onerror=alert(1)>"
        },
        "extras": {
          "method": "GET",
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
    "total": 1,
    "inProgress": 0,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
