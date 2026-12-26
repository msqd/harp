// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "request": {
    "method": "GET",
    "url": "/api/system/settings"
  },
  "status": 200,
  "contentType": "application/json",
  "body": {
    "applications": [
      "harp_apps.http_client",
      "harp_apps.proxy",
      "harp_apps.storage",
      "harp_apps.janitor",
      "harp_apps.dashboard",
      "harp_apps.update_check"
    ],
    "dashboard": {
      "enabled": true,
      "host": "[::]",
      "port": 4080,
      "metrics_port": null,
      "auth": {
        "type": "basic",
        "algorithm": "plaintext",
        "users": {
          "jane": {
            "password": "***"
          }
        }
      },
      "devserver": {
        "enabled": false,
        "port": null
      },
      "public_url": null
    },
    "http_client": {
      "type": "httpx.AsyncClient",
      "enabled": true,
      "transport": {
        "type": "harp_apps.http_client.aiohttp_transport.AiohttpTransport",
        "verify": true,
        "retries": 0
      },
      "proxy_transport": {
        "type": "harp_apps.http_client.transports.AsyncFilterableTransport"
      },
      "timeout": 30.0
    },
    "janitor": {
      "enabled": true,
      "period": 600,
      "old_after": 60
    },
    "proxy": {
      "enabled": true,
      "endpoints": [
        {
          "name": "orders",
          "port": 4000,
          "description": "Orders API of the fixtures",
          "max_request_body_size": null,
          "remote": {
            "min_pool_size": 1,
            "break_on": [
              "http_5xx"
            ],
            "check_after": 3600.0,
            "endpoints": [
              {
                "url": "http://orders-a.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "inherit"
                }
              },
              {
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
              {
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
              }
            ],
            "probe": {
              "method": "GET",
              "path": "/health",
              "headers": {},
              "interval": 10.0,
              "timeout": 5.0,
              "verify": true
            },
            "liveness": {
              "type": "inherit"
            }
          },
          "controller": {
            "type": "harp_apps.proxy.controllers.HttpProxyController",
            "dispatcher": {
              "type": "IAsyncEventDispatcher"
            }
          }
        },
        {
          "name": "search",
          "port": 4001,
          "description": null,
          "max_request_body_size": null,
          "remote": {
            "min_pool_size": 1,
            "break_on": [
              "network_error"
            ],
            "check_after": 10.0,
            "endpoints": [
              {
                "url": "https://search.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "inherit"
                }
              }
            ],
            "probe": null,
            "liveness": {
              "type": "inherit"
            }
          },
          "controller": {
            "type": "harp_apps.proxy.controllers.HttpProxyController",
            "dispatcher": {
              "type": "IAsyncEventDispatcher"
            }
          }
        },
        {
          "name": "internal",
          "port": null,
          "description": null,
          "max_request_body_size": null,
          "remote": null,
          "controller": {
            "type": "harp.controllers.RoutingController"
          }
        },
        {
          "name": "customer-notification-prefs-eu-1",
          "port": 4002,
          "description": null,
          "max_request_body_size": null,
          "remote": {
            "min_pool_size": 1,
            "break_on": [
              "network_error"
            ],
            "check_after": 10.0,
            "endpoints": [
              {
                "url": "http://notification-preferences.invalid/",
                "pools": [
                  "default"
                ],
                "liveness": {
                  "type": "inherit"
                }
              }
            ],
            "probe": null,
            "liveness": {
              "type": "inherit"
            }
          },
          "controller": {
            "type": "harp_apps.proxy.controllers.HttpProxyController",
            "dispatcher": {
              "type": "IAsyncEventDispatcher"
            }
          }
        }
      ],
      "max_recorded_body_size": 1048576,
      "max_request_body_size": 33554432,
      "request_body_budget": 134217728,
      "request_body_budget_client_share": 25.0,
      "client_read_timeout": 30.0,
      "min_request_body_rate": 1024,
      "request_body_grace_period": 10.0,
      "client_write_timeout": 30.0,
      "min_response_body_rate": 1024,
      "trusted_proxies": [],
      "tags": {
        "max_count": 20,
        "max_name_length": 64,
        "max_value_length": 255
      }
    },
    "storage": {
      "url": "sqlite+aiosqlite:///harp.db",
      "enabled": true,
      "migrate": true,
      "blobs": {
        "type": "sql"
      },
      "redis": null,
      "sampling": {
        "rate": 0.25,
        "endpoints": {}
      }
    },
    "update_check": {
      "enabled": true,
      "interval": "24h",
      "url": "https://pypi.org/pypi/harp-proxy/json"
    }
  }
} satisfies Recorded<Apps.Dashboard.SystemSettings>;
