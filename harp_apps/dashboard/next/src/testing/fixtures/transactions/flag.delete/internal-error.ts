// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "DELETE",
    "url": "/api/transactions/txSuccess000000000000000000/flags/favorite"
  },
  "status": 500,
  "contentType": "application/json",
  "body": {
    "status": 500,
    "code": "internal_error",
    "message": "Internal server error."
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
