// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txOverBudget000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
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
} satisfies Recorded<Apps.Dashboard.Transaction>;
