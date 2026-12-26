// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "PUT",
    "url": "/api/system/proxy",
    "body": {
      "endpoint": "unknown",
      "action": "down",
      "index": 0
    }
  },
  "status": 404,
  "contentType": "application/json",
  "body": {
    "status": 404,
    "code": "not_found",
    "message": "Endpoint not found: unknown"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
