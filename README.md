# HARP, the HTTP API Runtime Proxy

HARP is an open-source proxy that sits between your application and the HTTP APIs it calls. It adds caching, a circuit
breaker, a rules engine and a searchable record of the traffic, without changes to your code other than the base URL.
It runs in your infrastructure, next to your application.

Just testing.

[![PyPI](https://img.shields.io/pypi/v/harp-proxy.svg)](https://pypi.org/project/harp-proxy/)
[![CI/CD Pipeline Status](https://github.com/msqd/harp/actions/workflows/cicd.yml/badge.svg)](https://github.com/msqd/harp/actions/workflows/cicd.yml)
[![Documentation](https://readthedocs.org/projects/harp-proxy/badge/?version=stable)](https://docs.harp-project.net/en/stable/)
[![Python versions](https://img.shields.io/pypi/pyversions/harp-proxy.svg)](https://pypi.org/project/harp-proxy/)

**Community**:
[![Subscribe to release announcements](https://img.shields.io/badge/Subscribe_to_release_announcements-085E9F?logo=maildotru)](https://lists.harp-project.net/subscription/form)
[![Join our discord server](https://img.shields.io/badge/Join_our_discord_server-ffffff?logo=discord)](https://discord.gg/uZeqBadpZQ)

## What it is, and what it is not

HARP is a proxy for outgoing HTTP calls, written in Python, with one local port per remote API. You point your
application at HARP instead of at the remote API, and HARP forwards the request. Along the way it can answer from its
cache, stop sending traffic to a failing server, apply your own rules, and record the exchange so you can look at it in
a dashboard.

![Users reach your app, which calls HARP inside your infrastructure; HARP, with its database, cache, circuit breaker, dashboard, monitoring and alerting, calls external APIs 1, 2 and 3](https://raw.githubusercontent.com/msqd/harp/main/docs/images/diagrams/how-it-works-overview.svg)

HARP is released as `0.x` and is used by its authors in development and in production. Some features are less polished
than others and some APIs may still change between minor versions: the rules engine, for one, is documented as a preview
(see its [application page](https://docs.harp-project.net/en/stable/apps/rules/)). The
[upgrade guide](https://docs.harp-project.net/en/stable/operate/upgrading.html) says what to check when you move from one
version to the next.

Limits to know before relying on it:

- **Recording is best-effort.** Under load HARP sheds message detail first, then whole transactions, instead of slowing
  your traffic down (two known exceptions, in the HTTP cache: a slow write holds the end of the response,
  [#1347](https://github.com/msqd/harp/issues/1347), and a stalled storage database stops the proxy,
  [#1352](https://github.com/msqd/harp/issues/1352)). Treat the transaction record as an operational view, not as a
  complete account. A recorded request or response body is cut at 1 MiB by default (`proxy.max_recorded_body_size`). The
  [storage documentation](https://docs.harp-project.net/en/stable/apps/storage/) gives the measured capacity and the
  memory it needs.
- **Server-sent events and long-polling are not supported yet.** Responses are streamed to the client, but a stream that
  stays silent for longer than the read timeout is cut. Request bodies are read in full before they go upstream, and are
  limited to 32 MiB by default. See the [proxy application](https://docs.harp-project.net/en/stable/apps/proxy/).
- **PostgreSQL is the production database.** Install its driver with the `harp-proxy[postgresql]` extra. The default
  SQLite storage lives in memory and is for development. MySQL and MariaDB are not supported. See the
  [storage application](https://docs.harp-project.net/en/stable/apps/storage/).

## What you get

- [Caching](https://docs.harp-project.net/en/stable/features/caching.html) that follows HTTP caching headers (RFC 9111).
- A [circuit breaker](https://docs.harp-project.net/en/stable/features/circuit-breaker.html) with pools of remote URLs
  and health probes, off by default: you turn it on per endpoint, with its `remote.liveness` setting.
- A [rules engine](https://docs.harp-project.net/en/stable/apps/rules/) (preview) to change requests and responses with
  small Python scripts.
- An [audit log](https://docs.harp-project.net/en/stable/features/auditlog.html) of the transactions, shown in a
  [dashboard](https://docs.harp-project.net/en/stable/apps/dashboard/) protected by a login.
- [Prometheus metrics](https://docs.harp-project.net/en/stable/operate/prometheus.html) on the dashboard port, behind its
  login (or on an optional, unauthenticated `dashboard.metrics_port`). `--enable metrics` adds the request metrics.
- [Notifications](https://docs.harp-project.net/en/stable/apps/notifications/) of server errors (5xx) to Slack or Google
  Chat webhooks, once you enable the `notifications` application.

![The transactions list of the HARP dashboard](https://raw.githubusercontent.com/msqd/harp/main/docs/user/images/transactions.png)

## Try it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). HARP runs on Python 3.13 to 3.15; `-p 3.13` has
uv use one of them, and download it if needed. Start a proxy to [httpbin.org](https://httpbin.org) on port 4000, with the
dashboard on port 4080:

```bash
uvx -p 3.13 harp-proxy server --endpoint httpbin=4000:http://httpbin.org
```

HARP listens on every network interface, and the proxy port asks for no login; `--set dashboard.host=127.0.0.1` closes
the dashboard to the network, not the proxy port.

The dashboard asks for a login. HARP prints a generated password for the `admin` user in its output, on a line containing
`Dashboard login`. It changes at every start. To set your own users or to turn the login off, see the
[dashboard application](https://docs.harp-project.net/en/stable/apps/dashboard/) (`dashboard.auth`, or
`--set dashboard.auth.type=none`, which leaves the dashboard open to anyone who can reach its port). Scrapers and scripts
calling port 4080 must send credentials, or use `dashboard.metrics_port` for Prometheus.

In another terminal, send a few requests through the proxy:

```bash
curl "http://localhost:4000/get"
curl -X POST "http://localhost:4000/post"
```

Then open http://localhost:4080 and go to the *Transactions* tab.

With Docker, the same thing is:

```bash
docker run --init -it --rm -p 127.0.0.1:4000-4100:4000-4100 makersquad/harp-proxy server --endpoint httpbin=4000:http://httpbin.org
```

The ports are the same, published on `127.0.0.1` only, and the generated password is printed in the container output.

## Where to go next

The documentation is at https://docs.harp-project.net/en/stable/.

- [Quick start](https://docs.harp-project.net/en/stable/start/quick.html): the first run, explained. The
  [user guide](https://docs.harp-project.net/en/stable/user/) shows how to read the dashboard.
- [Run it in Docker](https://docs.harp-project.net/en/stable/start/docker.html): image tags, a configuration file and
  Docker Compose.
- [Run it on Kubernetes](https://docs.harp-project.net/en/stable/start/helm.html) with the Helm chart.
- [Operate it in production](https://docs.harp-project.net/en/stable/operate/): configuration, migrations, logging,
  metrics, upgrades.
- [Explore the features](https://docs.harp-project.net/en/stable/features/): caching, circuit breaker, rules, audit log,
  one page each.
- [Extend it](https://docs.harp-project.net/en/stable/develop/): write your own applications and customize the proxy.
- [Contribute](https://docs.harp-project.net/en/stable/contribute/): set up the sources, the architecture and how to send
  a change.

HARP Community Edition is licensed under the LGPL 3.0 or later, see
[LICENSE.rst](https://github.com/msqd/harp/blob/main/LICENSE.rst). To report a vulnerability, see
[SECURITY.md](https://github.com/msqd/harp/blob/main/SECURITY.md).

HARP is sponsored by [Makersquad](https://www.makersquad.fr/). The people who contributed to it are listed in
[CONTRIBUTORS.md](https://github.com/msqd/harp/blob/main/CONTRIBUTORS.md).
