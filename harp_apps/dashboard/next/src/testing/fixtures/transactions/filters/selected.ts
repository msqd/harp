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
          "name": "customer-notification-prefs-eu-1",
          "count": 1
        },
        {
          "name": "orders",
          "count": 40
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
          "count": 41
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
          "count": 41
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
          "count": 44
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
        "release-candidate": [
          {
            "name": "2026.10.01-canary.eu-west-1.blue+build.4f0c1d9e8b7a6f5e4d3c2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a2f1e0d",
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
