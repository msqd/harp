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

- A `Deployment` running `harp-proxy server`, configured from a `ConfigMap` holding `config`, your `harp.yaml`.
- A dashboard `Service` on the dashboard port (`config.dashboard.port`, 4080 by default), and one `Service` per endpoint
  of `config.proxy.endpoints` (on port 80, proxying to the endpoint's `port`, `8080` for the default `httpbin`
  endpoint).
- Optionally an `Ingress` (`ingress.enabled`) and a `HorizontalPodAutoscaler` (`autoscaling.enabled`).
- Optionally a PostgreSQL (`postgresql.enabled`).
- Optionally a `NetworkPolicy` (`networkPolicy.enabled`), and a second one isolating the bundled PostgreSQL.

## Main values

| Value                       | Default                  | Purpose                                                                  |
| --------------------------- | ------------------------ | ------------------------------------------------------------------------ |
| `config`                    | one `httpbin` endpoint   | HARP's configuration, your `harp.yaml` as is, written unchanged into the ConfigMap |
| `config.proxy.endpoints`    | `httpbin` on `8080`      | The proxied endpoints: one container port and one Service each, named after the endpoint |
| `config.dashboard.port`     | `4080`                   | HARP's dashboard port: the dashboard Service, probes and `helm test` follow it |
| `configSecret`              | `""`                     | A Secret whose `harp.yaml` key HARP merges over `config`, for passwords  |
| `services`                  | `{}`                     | Per endpoint name: the `name`, `type` and `annotations` of its Service   |
| `container`                 | `harp-proxy server`      | `command`, `subcommand`, `arguments` and `env` of the HARP container     |
| `image.repository`          | `makersquad/harp-proxy`  | The image; its tag (`image.tag`) is the chart's `appVersion`             |
| `image.digest`              | `""`                     | Pins the image, `repository:tag@sha256:...`; a release's packaged chart sets it |
| `image.pullPolicy`          | `IfNotPresent`           | The image pull policy                                                    |
| `imagePullSecrets`          | `[]`                     | Secrets to pull the image with                                           |
| `replicaCount`              | `1`                      | HARP pods, unless `autoscaling.enabled`                                  |
| `resources`                 | 250m CPU, 192Mi, 512Mi   | Requests and memory limit; the limit must hold the request body budget plus 200Mi |
| `service.type`              | `ClusterIP`              | Type of the dashboard Service                                            |
| `ingress.enabled`           | `false`                  | An Ingress to the dashboard (`ingress.className`, `hosts`, `tls`, `annotations`) |
| `autoscaling.enabled`       | `false`                  | A HorizontalPodAutoscaler (`minReplicas`, `maxReplicas`, CPU and memory targets) |
| `postgresql.enabled`        | `false`                  | Deploy a PostgreSQL next to HARP, for evaluation                         |
| `postgresql.image`          | `postgres`, pinned       | The official image, by tag and digest                                    |
| `postgresql.auth`           | `harp`, generated password | User, database, and `existingSecret` for your own password            |
| `postgresql.persistence`    | `8Gi`                    | Size and storage class of its volume                                     |
| `networkPolicy.enabled`     | `false`                  | Limit ingress to the HARP ports; `networkPolicy.egress.restrict` for egress; with `ingress.from`, a permanent peer lets any pod of the namespace with the `helm test` pod's labels in |
| `networkPolicy.egress.dns`  | any pod of the cluster   | Peers of the DNS rule (port 53) under restricted egress, in `dns.to`; empty list: values file or `--set-json`, not `--set` |
| `serviceAccount`            | created, no token        | `create`, `name`, `annotations`, `automountServiceAccountToken`          |
| `podAnnotations`            | `{}`                     | Annotations of the HARP pod                                              |
| `podSecurityContext`        | uid/gid 1000, seccomp    | Runs as the image's unprivileged user `harp`                             |
| `securityContext`           | read-only root, no caps  | No privilege escalation, every capability dropped, read-only filesystem  |
| `nodeSelector`              | `{}`                     | Scheduling of the HARP pod, with `tolerations` and `affinity`            |
| `tolerations`               | `[]`                     | Scheduling of the HARP pod                                               |
| `affinity`                  | `{}`                     | Scheduling of the HARP pod                                               |
| `nameOverride`              | `""`                     | Replaces the chart name in resource names                                |
| `fullnameOverride`          | `""`                     | Replaces the `<release>-harp-proxy` prefix of resource names             |

Helm merges `config` with the chart's defaults: a mapping merges into the default one, a list replaces it, so your
`config.proxy.endpoints` replaces the `httpbin` endpoint. Rendering fails when twice a request body cap
(`max_request_body_size`, proxy or endpoint) exceeds `config.proxy.request_body_budget`, or when
`resources.limits.memory` is under the budget plus 200Mi, HARP's defaults counting when unset. Endpoints given only in
the `configSecret` Secret get no Service: the chart never reads it.

The dashboard requires a login. Without `dashboard.auth` in `config`, HARP generates a password for the `admin`
user at each pod start and logs it once.

Settings holding a secret, `storage.url` with its password or the `dashboard.auth` hashes, go into the Secret named in
`configSecret`, never into `config`: it is mounted as an extra configuration file, out of the ConfigMap.
Pods do not roll when that Secret changes: restart them. `container.env` entries take a `valueFrom` too.

The bundled PostgreSQL is one pod with no backup and no replication: in production, leave it disabled and set
`storage.url` in the `configSecret` Secret to your own database. Its password is generated into a Secret kept
across upgrades, or read from the Secret named in `postgresql.auth.existingSecret`.

The default `podSecurityContext` and `securityContext` run the pod as uid and gid 1000, with a read-only root
filesystem (an `emptyDir` at `/tmp`), no privilege escalation and every capability dropped. Override them in your values
to change it, within the Pod Security Standards' restricted profile.

The chart's `values.schema.json` checks your values: an unknown key, a value of the wrong type, a weakened security
context, a key of `config` or `config.proxy` that is not a plain identifier (`proxy.max_request_body_size`), or the YAML
merge key `<<` at any depth of `config` fails rendering. So do two Services of one name, an endpoint's and the
dashboard's for instance. The values of 0.14 (`harp.settings`, `settings`, `harp.container`, `endpoints`,
`service.port`) fail rendering with the name of the value that replaces each.

## Documentation

- [Helm & Kubernetes](https://docs.harp-project.net/en/stable/start/helm.html): every value, the database, the ingress.
- [HARP documentation](https://docs.harp-project.net/en/stable/)
- [Source and issues](https://github.com/msqd/harp)
