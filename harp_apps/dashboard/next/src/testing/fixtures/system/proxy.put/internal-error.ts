// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "PUT",
    "url": "/api/system/proxy",
    "body": {
      "endpoint": "orders",
      "action": "down",
      "index": 0
    }
  },
  "status": 500,
  "contentType": "application/json",
  "body": {
    "status": 500,
    "code": "internal_error",
    "message": "Internal server error."
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
