// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/filters?from=nope"
  },
  "status": 400,
  "contentType": "application/json",
  "body": {
    "status": 400,
    "code": "invalid_parameter",
    "message": "Invalid 'from' datetime: expected ISO 8601, got 'nope'"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
