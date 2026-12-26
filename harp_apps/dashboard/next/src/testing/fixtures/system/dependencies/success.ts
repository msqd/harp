// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/system/dependencies"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "python": {
      "harp-proxy": "1.2.3",
      "httpx": "0.28.0",
      "pydantic": "2.12.0"
    }
  }
} satisfies Recorded<Apps.Dashboard.SystemDependencies>;
