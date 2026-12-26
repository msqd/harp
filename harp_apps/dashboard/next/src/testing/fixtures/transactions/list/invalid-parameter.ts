// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?page=nope"
  },
  "status": 400,
  "contentType": "application/json",
  "body": {
    "status": 400,
    "code": "invalid_parameter",
    "message": "Invalid 'page': expected an integer"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
