// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/system"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "version": "1.2.3",
    "revision": "abcdef0",
    "user": "jane",
    "development_only_settings": [
      {
        "name": "storage.url",
        "message": "SQLite storage is meant for development: use PostgreSQL in production."
      }
    ],
    "update": {
      "enabled": true,
      "current": "1.2.3",
      "latest": "1.2.4",
      "latest_patch": "1.2.4",
      "checked_at": "2026-10-01T12:30:00+00:00"
    }
  }
} satisfies Recorded<Apps.Dashboard.System>;
