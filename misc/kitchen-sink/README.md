# Kitchen Sink - HARP Demo Environment

A simplified demonstration environment for HARP's failover, health checks, and multi-endpoint routing capabilities.

## Architecture

```
                    ┌─────────────────────────────────────────────┐
                    │              Load Testing                   │
                    │           Locust (:8089)                    │
                    └─────────────┬───────────────────────────────┘
                                  │
          ┌───────────────────────┴───────────────────────┐
          ▼                                               ▼
┌──────────────────────┐                    ┌──────────────────────┐
│  proxy1 (:4000)      │                    │  proxy2 (:4001)      │
│  Primary: api1, api2 │                    │  Primary: api3, api4 │
│  Fallback: api3, api4│                    │  Fallback: api1, api2│
└─────────┬────────────┘                    └────────────┬─────────┘
          │                                              │
          └──────────────────┬───────────────────────────┘
                             │
     ┌───────────┬───────────┼───────────┬───────────┐
     ▼           ▼           ▼           ▼           │
┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐      │
│  api1   │ │  api2   │ │  api3   │ │  api4   │      │
│ :8001   │ │ :8002   │ │ :8003   │ │ :8004   │      │
│ httpbin │ │ httpbin │ │ httpbin │ │ httpbin │      │
└─────────┘ └─────────┘ └─────────┘ └─────────┘      │
```

### Backend Services
- **api1, api2, api3, api4**: Four httpbin services (ports 8001-8004)

### HARP Proxy Endpoints
- **proxy1** (port 4000): Primary pool → api1, api2 | Fallback pool → api3, api4
- **proxy2** (port 4001): Primary pool → api3, api4 | Fallback pool → api1, api2

HARP continuously probes all backends and automatically fails over to fallback pools when primary endpoints are unavailable.

## Quick Start

```bash
# Start the demo environment (local development mode)
make start

# Test it works
curl http://localhost:4000/get

# Check which services are running
./status.sh
```

## Running Modes

### 1. Local Development Mode (Default)

Runs harp-proxy using `uv run` from the local codebase with auto-reload on config changes.

```bash
make start
```

**Features:**
- Auto-reload on config file changes (requires `fswatch`)
- Uses local codebase
- Best for development

### 2. UVX Mode

Runs harp-proxy using `uvx` with a specific version from PyPI.

```bash
# Uses version from pyproject.toml by default
make start-uvx

# Or specify a version explicitly
make start-uvx VERSION=0.9.0
```

**Features:**
- Tests specific PyPI releases
- No local installation needed
- Good for testing published versions

### 3. Docker Mode

Runs harp-proxy as a Docker container from GHCR.

```bash
# Uses version from pyproject.toml by default
make start-docker

# Or specify a version explicitly
make start-docker VERSION=0.9.0

# With custom docker tag
make start-docker DOCKER_TAG=latest

# With custom platform
make start-docker DOCKER_PLATFORM=linux/arm64
```

**Features:**
- Fully containerized
- Good for production-like testing

## Control Scripts

### Start Services

```bash
./up.sh api1 api2      # Start specific services
./up.sh api1           # Start just api1
```

### Stop Services

```bash
./down.sh api1 api2    # Stop specific services
./down.sh api1         # Stop just api1
```

### Check Status

```bash
./status.sh            # Show all service status
```

### Stop Everything

```bash
make stop              # Stop all docker compose services
```

## Testing Failover

```bash
# 1. Start the environment
make start

# 2. Verify requests go to primary pool (api1 or api2)
curl http://localhost:4000/get

# 3. Stop primary pool
./down.sh api1 api2

# 4. Requests now failover to api3/api4
curl http://localhost:4000/get

# 5. Restart primary pool
./up.sh api1 api2

# 6. HARP automatically routes back to primary
curl http://localhost:4000/get
```

## Load Testing

Run Locust load tests against the proxy:

```bash
# Start locust with default settings (50 users)
./start_locust.sh

# Custom settings
USERS=100 SPAWN_RATE=20 ./start_locust.sh
```

Access the Locust UI at http://localhost:8089

## Metrics and Dashboard

`docker compose` also starts Prometheus and Grafana. HARP runs with the `metrics` application (`--enable metrics`) and
serves its metrics, without authentication, on port 9100 (`dashboard.metrics_port` in `etc/proxy.yml`): that one HARP
instance, serving `proxy1` and `proxy2`, is Prometheus' only scrape target. Prometheus also loads the shipped alert
rules, `../prometheus/alerts.yml`.

Open http://localhost:3000: the **HARP kitchen-sink** dashboard is the home page, no login (Grafana is read-only and
anonymous), and Prometheus and Grafana only listen on `127.0.0.1` (the proxy ports, the metrics port and httpbin listen on every interface, see [#1855](https://github.com/msqd/harp/issues/1855)). The dashboard needs HARP 0.14 or later: released 0.13 exposes the old metric names, so use local mode (`make start`) until then. It shows, per endpoint, the request rate, latency
(p50, p95, p99), 5xx error rate and upstream requests, plus the urls available in each pool.

To see the failover on it:

```bash
./down.sh api1 api2    # proxy1: its default pool drops to 0, its upstream requests move to the fallback pool
./up.sh api1 api2      # back to normal
```

While `api1` and `api2` are up, the panel "Upstream requests while the default pool is empty" shows no data: no fallback
traffic. It reads the pool gauge, as HARP counts upstream requests per endpoint, not per url.

Prometheus has its own UI at http://localhost:9090 (targets, rules, alerts).

## Configuration Files

- `etc/proxy.yml` - HARP configuration for local/uvx modes (uses localhost:8001-8004)
- `etc/proxy.docker.yml` - HARP configuration for Docker mode (uses Docker DNS: api1, api2, etc.)
- `etc/rules.yml` - Proxy rules engine configuration
- `etc/http_client.yml` - HTTP client settings
- `prometheus/` - Prometheus configuration and scrape target (`targets.yml` for local and uvx modes, `targets.docker.yml` for docker mode)
- `grafana/` - provisioned datasource and the dashboard (`grafana/dashboards/harp.json`)

## Access Points

| Service | URL | Description |
|---------|-----|-------------|
| proxy1 | http://localhost:4000 | Primary: api1, api2 / Fallback: api3, api4 |
| proxy2 | http://localhost:4001 | Primary: api3, api4 / Fallback: api1, api2 |
| Dashboard | http://localhost:4080 | HARP Dashboard (if enabled) |
| api1 | http://localhost:8001 | Backend httpbin service |
| api2 | http://localhost:8002 | Backend httpbin service |
| api3 | http://localhost:8003 | Backend httpbin service |
| api4 | http://localhost:8004 | Backend httpbin service |
| Locust | http://localhost:8089 | Load testing UI |
| Prometheus | http://localhost:9090 | Scrapes HARP (metrics on :9100), loads the alert rules |
| Grafana | http://localhost:3000 | "HARP kitchen-sink" dashboard (no login) |

## Requirements

- **Docker & Docker Compose** (required)
- **UV** (for local and uvx modes)
- **fswatch** (optional, for auto-reload in local mode)
