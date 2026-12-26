// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "DELETE",
    "url": "/api/transactions/txUnknown000000000000000000/flags/favorite"
  },
  "status": 404,
  "contentType": "application/json",
  "body": {
    "status": 404,
    "code": "not_found",
    "message": "Transaction not found"
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
