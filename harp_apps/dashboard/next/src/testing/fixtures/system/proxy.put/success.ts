// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "PUT",
    "url": "/api/system/proxy",
    "body": {
      "endpoint": "orders",
      "action": "down",
      "index": 0
    }
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "endpoints": [
      {
        "settings": {
          "name": "orders",
          "port": 4000,
          "description": "Orders API of the fixtures"
        },
        "remote": {
          "settings": {
            "min_pool_size": 1,
            "break_on": [
              "http_5xx"
            ],
            "check_after": 3600.0
          },
          "current_pool_name": "fallback",
          "probe": {
            "settings": {
              "method": "GET",
              "path": "/health",
              "headers": {},
              "interval": 10.0,
              "timeout": 5.0,
              "verify": true
            }
          },
          "current_pool": [
            "http://user:***@orders-c.invalid/"
          ],
          "endpoints": [
            {
              "settings": {
                "url": "http://orders-a.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "inherit"
                }
              },
              "status": -1,
              "failure_reasons": null
            },
            {
              "settings": {
                "url": "http://orders-b.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "naive",
                  "failure_threshold": 1,
                  "success_threshold": 1
                }
              },
              "status": -1,
              "failure_reasons": [
                "CONNECT_ERROR"
              ]
            },
            {
              "settings": {
                "url": "http://user:***@orders-c.invalid/",
                "pools": [
                  "fallback"
                ],
                "liveness": {
                  "type": "leaky",
                  "rate": 2.0,
                  "capacity": 30.0,
                  "threshold": 5.0
                }
              },
              "status": 0,
              "failure_reasons": null
            }
          ]
        }
      },
      {
        "settings": {
          "name": "search",
          "port": 4001,
          "description": null
        },
        "remote": {
          "settings": {
            "min_pool_size": 1,
            "break_on": [
              "network_error"
            ],
            "check_after": 10.0
          },
          "current_pool_name": "default",
          "probe": null,
          "current_pool": [
            "https://search.invalid/"
          ],
          "endpoints": [
            {
              "settings": {
                "url": "https://search.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "inherit"
                }
              },
              "status": 1,
              "failure_reasons": null
            }
          ]
        }
      },
      {
        "settings": {
          "name": "internal",
          "port": null,
          "description": null
        },
        "remote": null
      },
      {
        "settings": {
          "name": "customer-notification-prefs-eu-1",
          "port": 4002,
          "description": null
        },
        "remote": {
          "settings": {
            "min_pool_size": 1,
            "break_on": [
              "network_error"
            ],
            "check_after": 10.0
          },
          "current_pool_name": "default",
          "probe": null,
          "current_pool": [
            "http://notification-preferences.invalid/"
          ],
          "endpoints": [
            {
              "settings": {
                "url": "http://notification-preferences.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "inherit"
                }
              },
              "status": 1,
              "failure_reasons": null
            }
          ]
        }
      }
    ]
  }
} satisfies Recorded<Apps.Dashboard.SystemProxy>;
