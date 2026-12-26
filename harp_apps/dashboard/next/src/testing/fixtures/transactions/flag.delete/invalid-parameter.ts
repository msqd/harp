// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "DELETE",
    "url": "/api/transactions/txBinary0000000000000000000/flags/unknown"
  },
  "status": 400,
  "contentType": "application/json",
  "body": {
    "status": 400,
    "code": "invalid_parameter",
    "message": "Unknown flag"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
