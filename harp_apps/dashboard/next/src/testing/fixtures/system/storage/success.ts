// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/system/storage"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "settings": {
      "url": "sqlite+aiosqlite:///harp.db",
      "sampling": {
        "rate": 0.25
      }
    },
    "counts": {
      "transactions": 10,
      "messages": 15,
      "blobs": 7,
      "blobs.orphans": null
    },
    "sampled_at": {
      "transactions": "2026-10-01T12:30:00+00:00",
      "messages": "2026-10-01T12:30:00+00:00",
      "blobs": "2026-10-01T12:30:00+00:00",
      "blobs.orphans": "2026-10-01T12:30:00+00:00"
    },
    "period": 600
  }
} satisfies Recorded<Apps.Dashboard.SystemStorage>;
