// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/overview?timeRange=1w"
  },
  "status": 400,
  "contentType": "application/json",
  "body": {
    "status": 400,
    "code": "invalid_parameter",
    "message": "Invalid 'timeRange': expected one of 1h, 24h, 7d, 1m, 1y, got '1w'"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
