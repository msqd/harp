// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/filters?search=nostore"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "endpoint": {
      "values": [
        {
          "name": "customer-notification-prefs-eu-1",
          "count": 0
        },
        {
          "name": "orders",
          "count": 2
        },
        {
          "name": "search",
          "count": 0
        }
      ],
      "current": null
    },
    "method": {
      "values": [
        {
          "name": "GET",
          "count": 1
        },
        {
          "name": "POST",
          "count": 1
        },
        {
          "name": "PUT",
          "count": 0
        },
        {
          "name": "DELETE",
          "count": 0
        },
        {
          "name": "PATCH",
          "count": 0
        }
      ],
      "current": null
    },
    "status": {
      "values": [
        {
          "name": "2xx",
          "count": 2
        },
        {
          "name": "3xx",
          "count": 0
        },
        {
          "name": "4xx",
          "count": 0
        },
        {
          "name": "5xx",
          "count": 0
        },
        {
          "name": "ERR",
          "count": 0
        }
      ],
      "current": null
    },
    "flag": {
      "values": [
        {
          "name": "favorite",
          "count": 0
        },
        {
          "name": "NULL",
          "count": 2
        }
      ],
      "current": null,
      "fallbackName": "no flag"
    },
    "tpdex": {
      "values": [
        "min",
        "max"
      ],
      "current": {
        "min": null,
        "max": null
      }
    },
    "tags": {
      "values": {},
      "current": null
    }
  }
} satisfies Recorded<Apps.Dashboard.TransactionFilters>;
