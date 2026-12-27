// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?endpoint=gone"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [],
    "pages": 0,
    "total": 0,
    "inProgress": 0,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
