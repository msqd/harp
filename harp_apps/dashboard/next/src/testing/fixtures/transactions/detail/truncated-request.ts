// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txTruncatedRequest000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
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
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
