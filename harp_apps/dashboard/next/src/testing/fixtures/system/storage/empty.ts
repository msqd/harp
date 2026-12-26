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
      "url": "sqlite+aiosqlite:///empty.db",
      "sampling": {
        "rate": 0.25
      }
    },
    "counts": {},
    "sampled_at": {},
    "period": 600
  }
} satisfies Recorded<Apps.Dashboard.SystemStorage>;
