// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/filters?endpoint=orders&status=5xx&tag=env%3Astaging&tpdexmin=50"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "endpoint": {
      "values": [
        {
          "name": "orders",
          "count": 5
        },
        {
          "name": "search",
          "count": 3
        }
      ],
      "current": [
        "orders"
      ]
    },
    "method": {
      "values": [
        {
          "name": "GET",
          "count": 5
        },
        {
          "name": "POST",
          "count": 1
        },
        {
          "name": "PUT",
          "count": 1
        },
        {
          "name": "DELETE",
          "count": 1
        },
        {
          "name": "PATCH",
          "count": 1
        }
      ],
      "current": null
    },
    "status": {
      "values": [
        {
          "name": "2xx",
          "count": 5
        },
        {
          "name": "3xx",
          "count": 0
        },
        {
          "name": "4xx",
          "count": 1
        },
        {
          "name": "5xx",
          "count": 1
        },
        {
          "name": "ERR",
          "count": 1
        }
      ],
      "current": [
        "5xx"
      ]
    },
    "flag": {
      "values": [
        {
          "name": "favorite",
          "count": 1
        },
        {
          "name": "NULL",
          "count": 8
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
        "min": 50.0,
        "max": null
      }
    },
    "tags": {
      "values": {
        "env": [
          {
            "name": "production",
            "count": 1
          },
          {
            "name": "staging",
            "count": 1
          }
        ],
        "team": [
          {
            "name": "billing",
            "count": 1
          }
        ]
      },
      "current": {
        "env": [
          "staging"
        ]
      }
    }
  }
} satisfies Recorded<Apps.Dashboard.TransactionFilters>;
