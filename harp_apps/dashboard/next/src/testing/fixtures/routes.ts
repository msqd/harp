// Recorded from the dashboard API, do not edit: `make fixtures` writes it again.
export default {
  "system/info": {
    "method": "get",
    "path": "/api/system",
    "defaults": {}
  },
  "system/proxy": {
    "method": "get",
    "path": "/api/system/proxy",
    "defaults": {}
  },
  "system/proxy.put": {
    "method": "put",
    "path": "/api/system/proxy",
    "defaults": {}
  },
  "system/settings": {
    "method": "get",
    "path": "/api/system/settings",
    "defaults": {}
  },
  "system/dependencies": {
    "method": "get",
    "path": "/api/system/dependencies",
    "defaults": {}
  },
  "system/storage": {
    "method": "get",
    "path": "/api/system/storage",
    "defaults": {}
  },
  "overview/history": {
    "method": "get",
    "path": "/api/overview",
    "defaults": {
      "timeRange": "24h"
    }
  },
  "overview/summary": {
    "method": "get",
    "path": "/api/overview/summary",
    "defaults": {}
  },
  "transactions/list": {
    "method": "get",
    "path": "/api/transactions",
    "defaults": {
      "page": "1"
    }
  },
  "transactions/filters": {
    "method": "get",
    "path": "/api/transactions/filters",
    "defaults": {}
  },
  "transactions/detail": {
    "method": "get",
    "path": "/api/transactions/:id",
    "defaults": {}
  },
  "transactions/flag.put": {
    "method": "put",
    "path": "/api/transactions/:id/flags/:flag",
    "defaults": {}
  },
  "transactions/flag.delete": {
    "method": "delete",
    "path": "/api/transactions/:id/flags/:flag",
    "defaults": {}
  },
  "blobs/detail": {
    "method": "get",
    "path": "/api/blobs/:id",
    "defaults": {}
  }
} as const;
