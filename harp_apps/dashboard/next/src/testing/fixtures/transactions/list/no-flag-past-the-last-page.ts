// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions?flag=NULL&page=9"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "items": [],
    "pages": 2,
    "total": 44,
    "inProgress": 1,
    "perPage": 40
  }
} satisfies Recorded<Apps.Dashboard.TransactionList>;
