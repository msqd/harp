// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/overview?timeRange=7d"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "transactions": [
      {
        "datetime": "2026-09-24T00:00:00+00:00",
        "count": null,
        "errors": null,
        "cached": 0,
        "meanDuration": null,
        "meanTpdex": null,
        "partial": false
      },
      {
        "datetime": "2026-09-25T00:00:00+00:00",
        "count": null,
        "errors": null,
        "cached": 0,
        "meanDuration": null,
        "meanTpdex": null,
        "partial": false
      },
      {
        "datetime": "2026-09-26T00:00:00+00:00",
        "count": null,
        "errors": null,
        "cached": 0,
        "meanDuration": null,
        "meanTpdex": null,
        "partial": false
      },
      {
        "datetime": "2026-09-27T00:00:00+00:00",
        "count": null,
        "errors": null,
        "cached": 0,
        "meanDuration": null,
        "meanTpdex": null,
        "partial": false
      },
      {
        "datetime": "2026-09-28T00:00:00+00:00",
        "count": 1,
        "errors": 0,
        "cached": 0,
        "meanDuration": 64.0,
        "meanTpdex": null,
        "partial": false
      },
      {
        "datetime": "2026-09-29T00:00:00+00:00",
        "count": null,
        "errors": null,
        "cached": 0,
        "meanDuration": null,
        "meanTpdex": null,
        "partial": false
      },
      {
        "datetime": "2026-09-30T00:00:00+00:00",
        "count": 1,
        "errors": 0,
        "cached": 0,
        "meanDuration": 125.0,
        "meanTpdex": 98.0,
        "partial": false
      },
      {
        "datetime": "2026-10-01T00:00:00+00:00",
        "count": 8,
        "errors": 2,
        "cached": 1,
        "meanDuration": 480.8333333333333,
        "meanTpdex": 62.0,
        "partial": true,
        "dropped": {
          "messages": 6,
          "transactions": 3
        }
      }
    ],
    "errors": {
      "count": 2,
      "rate": 0.2
    },
    "count": 10,
    "meanDuration": 403.56666666666666,
    "meanTpdex": 67.14285714285714,
    "timeRange": "7d",
    "sampling": {
      "rate": 1
    }
  }
} satisfies Recorded<Apps.Dashboard.Overview>;
