# HARP

[![Artifact Hub](https://img.shields.io/endpoint?url=https://artifacthub.io/badge/repository/harp)](https://artifacthub.io/packages/helm/harp/harp-proxy)

[HARP](https://github.com/msqd/harp) is an open-source API runtime proxy that improves the reliability, performance,
security and observability of the APIs you use. This chart deploys it on Kubernetes: the proxy, its dashboard, and
optionally a PostgreSQL for its storage.

The chart version is the HARP version, and the chart pulls the `makersquad/harp-proxy` image of that version.

## Install

```shell
helm upgrade --install my-proxy oci://ghcr.io/msqd/charts/harp-proxy --version <version>
```

Without `--version`, helm takes the latest published chart. `my-proxy` is the name of the release: choose any name.
Requires Kubernetes 1.23 or later.

## What it deploys

- A `Deployment` running `harp-proxy server`, configured from a `ConfigMap`.
- A dashboard `Service` on port 4080 (`service.port`), and one `Service` per entry of `endpoints` (on port 80, proxying
  to the container port named in `endpoints[].port`, `8080` for the default `httpbin` endpoint).
- Optionally an `Ingress` (`ingress.enabled`) and a `HorizontalPodAutoscaler` (`autoscaling.enabled`).
- Optionally a PostgreSQL (`postgresql.enabled`).
- Optionally a `NetworkPolicy` (`networkPolicy.enabled`), and a second one isolating the bundled PostgreSQL.

## Main values

| Value                       | Default                  | Purpose                                                                  |
| --------------------------- | ------------------------ | ------------------------------------------------------------------------ |
| `image.repository`          | `makersquad/harp-proxy`  | The image; its tag is the chart's `appVersion`                           |
| `image.digest`              | `""`                     | Pins the image, `repository:tag@sha256:...`; a release's packaged chart sets it |
| `service.port`              | `4080`                   | Port of the dashboard service                                            |
| `endpoints`                 | one `httpbin` on `8080`  | The proxied endpoints, one container port and one service each           |
| `harp.settings`             | `{}`                     | Extra HARP settings, rendered into the ConfigMap                         |
| `harp.existingSecret`       | `""`                     | A Secret whose `harp.yaml` key HARP merges over `harp.settings`          |
| `postgresql.enabled`        | `false`                  | Deploy a PostgreSQL next to HARP, for evaluation                         |
| `postgresql.image`          | `postgres`, pinned       | The official image, by tag and digest                                    |
| `networkPolicy.enabled`     | `false`                  | Limit ingress to the HARP ports; `networkPolicy.egress.restrict` for egress; with `ingress.from`, a permanent peer lets any pod of the namespace with the `helm test` pod's labels in |
| `networkPolicy.egress.dns`  | any pod of the cluster   | Peers of the DNS rule (port 53) under restricted egress, in `dns.to`; empty list: values file or `--set-json`, not `--set` |
| `podSecurityContext`        | uid/gid 1000, seccomp    | Runs as the image's unprivileged user `harp`                             |
| `securityContext`           | read-only root, no caps  | No privilege escalation, every capability dropped, read-only filesystem  |

The dashboard requires a login. Without `dashboard.auth` in `harp.settings`, HARP generates a password for the `admin`
user at each pod start and logs it once.

Settings holding a secret, `storage.url` with its password or the `dashboard.auth` hashes, go into the Secret named in
`harp.existingSecret`, never into `harp.settings`: it is mounted as an extra configuration file, out of the ConfigMap.
Pods do not roll when that Secret changes: restart them. `harp.container.env` entries take a `valueFrom` too.

The bundled PostgreSQL is one pod with no backup and no replication: in production, leave it disabled and set
`storage.url` in the `harp.existingSecret` Secret to your own database. Its password is generated into a Secret kept
across upgrades, or read from the Secret named in `postgresql.auth.existingSecret`.

The default `podSecurityContext` and `securityContext` run the pod as uid and gid 1000, with a read-only root
filesystem (an `emptyDir` at `/tmp`), no privilege escalation and every capability dropped. Override them in your values
to change it, within the Pod Security Standards' restricted profile.

The chart's `values.schema.json` checks your values: an unknown key, a value of the wrong type, a weakened security
context, a key of `harp.settings` that is not a plain identifier (`proxy.max_request_body_size`, `<<`) or one of the
proxy keys the chart owns under `harp.settings.proxy` fails rendering.

## Documentation

- [Helm & Kubernetes](https://docs.harp-project.net/en/stable/start/helm.html): every value, the database, the ingress.
- [HARP documentation](https://docs.harp-project.net/en/stable/)
- [Source and issues](https://github.com/msqd/harp)
