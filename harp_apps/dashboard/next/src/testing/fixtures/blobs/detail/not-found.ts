// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/blobs/0000000000000000000000000000000000000000"
  },
  "status": 404,
  "contentType": "application/json",
  "body": {
    "status": 404,
    "code": "not_found",
    "message": "Blob not found."
  }
} satisfies Recorded<Apps.Dashboard.ApiError>;
