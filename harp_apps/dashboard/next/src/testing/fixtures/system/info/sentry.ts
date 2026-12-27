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
    "user": null,
    "development_only_settings": [
      {
        "name": "storage.url",
        "message": "SQLite storage is meant for development: use PostgreSQL in production."
      },
      {
        "name": "dashboard.auth.type",
        "message": "Dashboard authentication is disabled (dashboard.auth.type=none): the dashboard is unauthenticated and exposes proxied traffic to anyone who can reach [::]:4080. Use dashboard.auth.type=basic."
      }
    ],
    "update": {
      "enabled": true,
      "current": "1.2.3",
      "latest": null,
      "latest_patch": null,
      "checked_at": null
    },
    "sentry_dsn": "https://publickey@sentry.example.com/1"
  }
} satisfies Recorded<Apps.Dashboard.System>;
