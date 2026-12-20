# HARP

HARP is an open-source API runtime proxy. It runs in your infrastructure, close to your applications, and improves the
reliability, performance, security and observability of the HTTP APIs they call. It ships with a web dashboard to
inspect the proxied traffic.

This image runs HARP from the version published on [PyPI](https://pypi.org/project/harp-proxy/). The source is on
[GitHub](https://github.com/msqd/harp).

## Quick start

```shell
docker run --init -it --rm -p 4000-4100:4000-4100 makersquad/harp-proxy server --endpoint httpbin=4000:http://httpbin.org
```

The dashboard is then on <http://localhost:4080>. It asks for a login: HARP generates a password for the `admin` user at
each start and prints it once in the container logs (`docker logs <container> 2>&1 | grep "Dashboard login"`). The
proxy for the endpoint above answers on <http://localhost:4000>.

## Tags

| Tag | What it is |
| --- | --- |
| `X.Y.Z` | A stable release, for example `0.15.0`. |
| `X.Y` | The latest stable release of a minor line. |
| `X` | The highest stable release of a major. |
| `latest` | The highest stable release overall. A patch release on an older line does not move `X` or `latest`. |
| `X.Y.Z-rcN` | A pre-release (any pre-release suffix). Exact tag only. |
| `unstable` | The latest commit of the `main` branch. |
| `<branch>-git` | The latest commit of a version branch, for example `0.15-git`. |

Pin an `X.Y.Z` tag in production.

## Image

- Ports: `4000-4999` are exposed. The dashboard listens on `4080`; each endpoint you configure listens on its own
  port.
- User: it runs as the non-root user `harp` (uid 1000), with no init process. Add `--init` to `docker run` (or
  `init: true` in Compose).
- Data: `/data` is owned by uid 1000. Point `storage.url` at `sqlite+aiosqlite:////data/harp.db` and mount a volume
  there to keep the database; without `storage.url`, storage is in memory.
- Configuration: mount a file at `/etc/harp.yaml`.
- Health check: the image fetches `/healthz` on port `4080`.
- Entrypoint: `harp-proxy`, so `server` is the command that starts the proxy.

```shell
docker run --init -d -p 4000-4100:4000-4100 \
  --volume $(pwd)/harp.yaml:/etc/harp.yaml \
  --volume harp-data:/data \
  makersquad/harp-proxy server
```

## Links

- [Documentation](https://docs.harp-project.net/en/stable/)
- [Install with Docker and Docker Compose](https://docs.harp-project.net/en/stable/start/docker.html)
- [Changelog](https://docs.harp-project.net/en/stable/changelogs/index.html)
- [Source and issues](https://github.com/msqd/harp)

## Mirror

Each tag is also published to the GitHub Container Registry: `ghcr.io/msqd/harp`.

```shell
docker pull ghcr.io/msqd/harp:latest
```

## Verify an image

Release images carry a signed build provenance and an SBOM attestation, and OCI labels (`version`, `revision`,
`source`). With the [GitHub CLI](https://cli.github.com/):

```shell
gh attestation verify oci://ghcr.io/msqd/harp:X.Y.Z --repo msqd/harp
```
