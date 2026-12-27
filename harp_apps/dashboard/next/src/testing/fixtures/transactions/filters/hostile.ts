// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/transactions/filters"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "endpoint": {
      "values": [
        {
          "name": "<script>alert(1)</script>",
          "count": 1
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
          "count": 0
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
          "count": 1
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
          "count": 1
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
      "values": {
        "<b>markup</b>": [
          {
            "name": "<img src=x onerror=alert(1)>",
            "count": 1
          }
        ],
        "bidi": [
          {
            "name": "invoice\u202efdp.exe",
            "count": 1
          }
        ],
        "callback": [
          {
            "name": "http://host:80/a,b?c=d&e=f",
            "count": 1
          }
        ],
        "control": [
          {
            "name": "a\u0007b\nc",
            "count": 1
          }
        ],
        "empty": [
          {
            "name": "",
            "count": 1
          }
        ],
        "long": [
          {
            "name": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
            "count": 1
          }
        ]
      },
      "current": null
    }
  }
} satisfies Recorded<Apps.Dashboard.TransactionFilters>;
