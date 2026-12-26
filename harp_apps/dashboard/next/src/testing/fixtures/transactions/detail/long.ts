// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/txLong000000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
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
  }
} satisfies Recorded<Apps.Dashboard.Transaction>;
