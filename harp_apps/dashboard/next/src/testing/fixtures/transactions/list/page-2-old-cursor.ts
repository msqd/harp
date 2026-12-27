// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?page=2&cursor=000000000000000000000000000"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [],
    "pages": 0,
    "total": 0,
    "inProgress": 1,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
