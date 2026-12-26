// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/filters?tag=env"
  },
  "status": 400,
  "contentType": "application/json",
  "body": {
    "status": 400,
    "code": "invalid_parameter",
    "message": "Invalid 'tag' filter: expected key:value, got 'env'"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
