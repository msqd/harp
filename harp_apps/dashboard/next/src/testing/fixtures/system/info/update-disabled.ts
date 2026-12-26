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
      "enabled": false,
      "current": "1.2.3",
      "latest": null,
      "latest_patch": null,
      "checked_at": null
    }
  }
} satisfies Recorded<Apps.Dashboard.System>;
