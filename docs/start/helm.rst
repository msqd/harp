Helm & Kubernetes
=================

Each release publishes the ``harp-proxy`` chart to the ``oci://ghcr.io/msqd/charts`` registry. The chart version is
the HARP version, and the chart pulls the :doc:`Docker image <docker>` of that version by default. It is listed on
`Artifact Hub <https://artifacthub.io/packages/helm/harp/harp-proxy>`_, with its README, the changes of each version and
the security report of the HARP and PostgreSQL images. It needs Kubernetes 1.23 or later.

Install or upgrade
::::::::::::::::::

.. parsed-literal::

    helm upgrade --install my-proxy oci://ghcr.io/msqd/charts/harp-proxy --version |chart_version|

This installs (or upgrades) HARP |chart_version|. Without ``--version``, helm takes the latest published chart. The «my-proxy»
string is the name of the release: choose any name you want.

Verify the chart
::::::::::::::::

Each published chart carries a build provenance attestation, signed by the release workflow of this repository. Check it
with the `GitHub CLI <https://cli.github.com/>`_:

.. parsed-literal::

    gh attestation verify oci://ghcr.io/msqd/charts/harp-proxy:|chart_version| -R msqd/harp

Container
:::::::::

The pod runs the image entrypoint, ``harp-proxy server``, reading the chart's ConfigMap at ``/etc/harp.yaml``. The image
has no init process: ``harp-proxy`` runs as PID 1 and stops cleanly on ``SIGTERM``, so Kubernetes needs none.

By default the pod runs as the image's unprivileged user (uid and gid 1000), with a read-only root filesystem, no
privilege escalation and every capability dropped; an ``emptyDir`` is mounted at ``/tmp``. Override
``podSecurityContext`` and ``securityContext`` in your values to change it, within the Pod Security Standards'
`restricted profile <https://kubernetes.io/docs/concepts/security/pod-security-standards/#restricted>`_: the values
schema refuses a context without ``runAsNonRoot: true``, a ``RuntimeDefault`` or ``Localhost`` seccomp profile,
``allowPrivilegeEscalation: false`` and ``capabilities.drop: [ALL]``, or one that runs as uid 0, is privileged, or adds
a capability other than ``NET_BIND_SERVICE``. The same holds for the bundled PostgreSQL's
``postgresql.podSecurityContext`` and ``postgresql.securityContext``.

HARP never calls the Kubernetes API, so no pod mounts a service account token: ``serviceAccount.automountServiceAccountToken``
is ``false`` and applies to the service account, the HARP pod and the ``helm test`` pod (the bundled PostgreSQL pod never
mounts one). Set it to ``true`` only if you need the token.


Configuration
:::::::::::::

``config`` holds HARP's configuration, your ``harp.yaml`` as is (see :doc:`/config/index`): the chart writes it
unchanged into its ConfigMap, which the pod reads at ``/etc/harp.yaml``. For example:

.. code:: yaml

    config:
      proxy:
        endpoints:
          - name: api
            port: 8080
            url: https://api.example.com/
          - name: upload
            port: 8081
            url: https://upload.example.com/
            max_request_body_size: 64MiB
        request_body_budget: 256MiB
      dashboard:
        port: 4080

Helm merges ``config`` with the chart's defaults, which hold one ``httpbin`` endpoint: a mapping merges into the
default one, a list replaces it. Your ``config.proxy.endpoints`` replaces the ``httpbin`` endpoint, an empty list
removes it, and a ``config`` without endpoints keeps it.

The chart reads three things from ``config``, and fails rendering, naming the values to change, when they would not
work:

- **The endpoints**, ``config.proxy.endpoints``: each needs a ``name`` (at most 15 lowercase letters, digits and inner
  hyphens: it names a container port) and a ``port``. Two endpoints on the same port, or one on the dashboard port,
  fail rendering.
- **The dashboard port**, ``config.dashboard.port``, HARP's default ``4080`` when unset. The chart needs the dashboard
  (its port serves the probes, its Service the ingress and ``helm test``): ``dashboard.enabled: false``, or
  ``--disable dashboard`` in ``container.arguments``, fails rendering. ``config.dashboard.metrics_port`` gets no
  container port, Service or network policy port from the chart.
- **The request body sizes**. A request body is held in memory about twice, so HARP refuses to start when twice a
  ``max_request_body_size`` (``config.proxy``'s, HARP's default ``32MiB`` when unset, or an endpoint's) exceeds
  ``config.proxy.request_body_budget`` (HARP's default ``128MiB`` when unset): the chart fails rendering instead of
  rendering a pod that would crash. ``unlimited``, in any case and with spaces around as HARP reads it, passes
  through untouched and passes the check: it removes the per-request cap; bodies are still bounded by half of the
  budget. Rendering also fails when
  ``resources.limits.memory`` is under the budget plus ``200Mi``, the rest of HARP's memory. To accept larger bodies,
  raise the cap, the budget and the limit together:
  ``--set config.proxy.max_request_body_size=100MiB --set config.proxy.request_body_budget=256MiB --set
  resources.limits.memory=1Gi``.

The keys of ``config`` and of ``config.proxy`` are plain identifiers, lowercase letters and digits in words joined by
single underscores (``storage``, ``http_cache``, ``max_recorded_body_size``), which HARP takes literally. Any other
key fails rendering, refused by the values schema and, with the schema bypassed, by the chart: a key holding ``.``,
``:`` or ``__``, which HARP expands into nested settings (``proxy.max_request_body_size``), one with a leading or
trailing ``_``, which HARP strips (``proxy_``), and the YAML merge key ``<<``. Write nested settings as nested mappings.
The merge key ``<<`` is refused at any depth of ``config`` too (``config.dashboard``, an endpoint), as HARP's YAML
loader merges it: write the keys themselves.

The ConfigMap is readable by anyone who can read ConfigMaps in the namespace: keep passwords out of ``config``, in a
:ref:`settings Secret <helm-settings-secret>`.


Services
::::::::

The dashboard gets a ``<release>-harp-proxy-dashboard`` service, of type ``service.type``, on the dashboard port
(``config.dashboard.port``). Each endpoint of ``config.proxy.endpoints`` gets a service too: a ``foobar`` endpoint
gets an internal ``<release>-harp-proxy-foobar`` service in your cluster, on port 80, that your applications can use
as the proxied endpoint. ``services.<endpoint name>`` sets its ``name``, its ``type`` (``ClusterIP`` by default,
``NodePort`` or ``LoadBalancer``) and its ``annotations``, here for the default ``httpbin`` endpoint:

.. code:: yaml

    services:
      httpbin:
        type: LoadBalancer
        annotations:
          service.beta.kubernetes.io/aws-load-balancer-internal: "true"

A key of ``services`` that names no endpoint fails rendering, as do two Services of one name: an endpoint named
``dashboard`` (or ``database`` with the bundled PostgreSQL) whose Service would take the name of the chart's own, or a
``services.<endpoint name>.name`` equal to another Service's name. Set ``services.<endpoint name>.name`` to another
name: the dashboard Service's name follows only the release name, ``nameOverride`` and ``fullnameOverride``.

After an install, the chart notes give the ``kubectl port-forward`` commands for each service, and ``helm test
<release>`` checks the dashboard service answers. Endpoints declared only in the settings Secret get no service: the
chart never reads it.


Ingress
:::::::

You can enable the dashboard ingress by setting ``ingress.enabled`` to ``true`` in your values.

The dashboard requires a login. Without ``dashboard.auth``, HARP generates a password for the ``admin`` user at each pod
start and prints it once in the pod logs (``kubectl logs <pod> | grep "Dashboard login"``), so it changes whenever the
pod restarts. To choose your own users, set ``dashboard.auth`` (see :doc:`/apps/dashboard/index`) in a :ref:`settings
Secret <helm-settings-secret>`, with password hashes (``pbkdf2_sha256``), never plain passwords. ``config`` works
too, but is rendered into the chart's ConfigMap, readable by anyone who can read ConfigMaps in the namespace.
``dashboard.auth.type: none`` serves the dashboard unauthenticated and logs a warning at every start: do not use it with
a public ingress.


Network policy
::::::::::::::

By default every pod of the cluster reaches HARP's ports. Set ``networkPolicy.enabled`` to ``true`` and the chart renders
a ``NetworkPolicy`` selecting the HARP pod: only the dashboard port and the ports of your ``config.proxy.endpoints``
accept traffic, from the peers listed in ``networkPolicy.ingress.from`` (``podSelector``, ``namespaceSelector`` or
``ipBlock`` entries; empty means any source). Your ingress controller and client applications must match one of them.
When the list is not empty, the chart appends a peer for the ``helm test`` pod, which carries its own labels
(``app.kubernetes.io/name: <chart>-test``, ``app.kubernetes.io/instance: <release>``, ``app.kubernetes.io/component:
test``) so the policy neither restricts its egress nor blocks it from the dashboard: ``helm test`` passes with the
policy on. The peer is a permanent label match, in HARP's namespace only, rendered whether or not ``helm test`` runs:
any pod of that namespace carrying those labels reaches HARP's ports.

Egress is open by default, as upstreams are arbitrary. Set ``networkPolicy.egress.restrict`` to ``true`` to restrict it
to DNS, the bundled PostgreSQL if enabled, and the peers in ``networkPolicy.egress.to``: list your upstreams and your
own database there. The DNS rule allows UDP and TCP port 53 to the peers in ``networkPolicy.egress.dns.to``, by default
``namespaceSelector: {}``, that is any pod of the cluster. It does not cover a resolver outside the pod network:
NodeLocal DNSCache, a ``hostNetwork`` resolver or an external one. Set ``networkPolicy.egress.dns.to`` to its pods or to
an ``ipBlock``; an empty list allows port 53 to any destination. On the command line, ``--set
'networkPolicy.egress.dns.to=[]'`` sets the string ``'[]'``, which the values schema refuses: use a values file or
``--set-json 'networkPolicy.egress.dns.to=[]'``.

With ``postgresql.enabled``, a second policy lets only the HARP pod reach the bundled PostgreSQL, on port 5432.

A policy only takes effect on a cluster whose network plugin enforces ``NetworkPolicy``; the chart is tested by its
render only.


Database
::::::::

By default HARP stores its transactions in an in-memory SQLite database, one per pod: they are lost when the pod
restarts, and two replicas do not share them.

That database lives in the pod's memory and grows with the traffic recorded: the janitor deletes transactions older
than ``janitor.old_after`` days (60 by default), far longer than a pod's memory limit lasts under steady traffic, so
the pod reaches its limit and is restarted, losing what it recorded. Use PostgreSQL (below), or lower
``config.janitor.old_after``.

**Bundled PostgreSQL, for evaluation.** Set ``postgresql.enabled`` to ``true`` and the chart deploys a PostgreSQL next
to HARP, which uses it with no other setting:

.. code:: shell

    helm upgrade --install my-proxy oci://ghcr.io/msqd/charts/harp-proxy --set postgresql.enabled=true

It is one pod of the official ``postgres`` image, pinned by tag and digest (``postgresql.image``), run as its
unprivileged user under the same restrictions as the HARP pod, with its data on a ``PersistentVolumeClaim`` of 8 GiB
(``postgresql.persistence``). The HARP pod waits for it to accept connections before it starts. There is no backup, no
replication and no metrics exporter.

The password is generated at the first install into the ``<release>-harp-proxy-database`` Secret, and kept across
``helm upgrade``: PostgreSQL only reads it when it creates the database. HARP and PostgreSQL read it from the Secret,
so it is in no ConfigMap and in no pod spec. ``helm uninstall`` keeps the Secret and the data volume: a reinstall under
the same name finds the database and its password. To start over, delete both
(``kubectl delete secret,pvc -l app.kubernetes.io/instance=<release>,app.kubernetes.io/component=database``).

To bring your own password, create a Secret and name it in ``postgresql.auth.existingSecret`` (the key is
``postgresql.auth.existingSecretPasswordKey``, ``password`` by default). The password goes into HARP's storage url as
is: keep it to letters, digits and ``-._~``. Use one too when a tool renders the chart without access to the cluster
(``helm template``, Argo CD): the chart cannot read the Secret it generated there, and would generate a new password at
each render, which the existing database refuses.

**Your own PostgreSQL, for production.** Leave ``postgresql.enabled`` off and set ``storage.url`` (see
:doc:`/apps/storage/index`) in a settings Secret, below: in ``config``, its password would be rendered into the
chart's ConfigMap, readable by anyone who can read ConfigMaps in the namespace.

.. _helm-settings-secret:

Settings from a Secret
::::::::::::::::::::::

Settings that hold a secret, such as ``storage.url`` with its password or the ``dashboard.auth`` hashes, go into a
Secret of yours under a ``harp.yaml`` key, named in ``configSecret``. With a ``harp.yaml`` file such as:

.. code:: yaml

    storage:
      url: postgresql+asyncpg://harp:<password>@db.example.com:5432/harp

create the Secret from it, then name it in your values:

.. code:: shell

    kubectl create secret generic harp-settings --from-file=harp.yaml

.. code:: yaml

    configSecret: harp-settings

The chart mounts that key read-only at ``/etc/harp-secret/harp.yaml`` and starts ``harp-proxy server --file
/etc/harp-secret/harp.yaml``. HARP reads ``/etc/harp.yaml`` (the ConfigMap, from ``config``), then each ``--file``,
then the ``HARP_*`` environment variables, each merged over the previous ones: a key of the Secret overrides the same
key of ``config``, and the other keys of both apply. The chart only names the Secret, never reads it: its content is
in no ConfigMap, no pod spec and no Helm release, and the chart cannot check it. Endpoints declared there get no
container port and no Service, and their sizes escape the render checks: declare endpoints in ``config``. The pod does
not start until the Secret exists.

Pods roll when the ConfigMap changes, not when this Secret does, since the chart does not own it: after changing it,
restart them with ``kubectl rollout restart deployment/<release>-harp-proxy``.

A single value can also come from a Secret through an environment variable: an entry of ``container.env`` takes a
``valueFrom`` as Kubernetes defines it, and ``HARP_*`` variables override every file (``__`` separates the levels):

.. code:: yaml

    container:
      env:
        HARP_STORAGE__URL:
          valueFrom:
            secretKeyRef:
              name: harp-db
              key: url

With the bundled PostgreSQL enabled, the chart sets ``HARP_STORAGE__URL`` itself: leave ``storage.url`` out of the
Secret and of ``config``.

Behind an ingress controller or load balancer, HARP sees its address as the client's: all clients then share one
``proxy.request_body_budget_client_share`` of the request body budget (see :ref:`request body budget
<proxy-request-body-budget>`). List the ingress controller pods' address range in ``config.proxy.trusted_proxies`` so
each client gets its own share, or raise ``config.proxy.request_body_budget_client_share`` (up to ``100``).

``HARP_*`` variables set through ``container.env``, like the settings Secret, override ``config`` without the chart
checking them: an endpoint's port or a request body size changed there escapes the render checks.


Pinning the image
:::::::::::::::::

The packaged chart of a release pins the image by the digest of the one the release pushed
(``makersquad/harp-proxy:<version>@sha256:...``), so a moved tag cannot change what runs. The chart of a development
checkout (``unstable``) pulls by tag only. To pin another image, or to drop the pin, set ``image.digest``:

.. code-block:: shell

    helm upgrade --install harp oci://ghcr.io/msqd/charts/harp-proxy --set-string image.digest=sha256:abababababababababababababababababababababababababababababababab
    helm upgrade --install harp oci://ghcr.io/msqd/charts/harp-proxy --set-string image.digest=   # tag only

Change ``image.tag`` and ``image.digest`` together: a digest keeps the image it names, whatever the tag says.


Values
::::::

The chart ships a ``values.schema.json``: ``helm install``, ``helm upgrade``, ``helm template`` and ``helm lint`` check
your values against it and fail on an unknown key (a typo), a value of the wrong type, a value outside its choices
(``service.type``, ``image.pullPolicy``, an ingress ``pathType``) or a weakened security context. In ``config``, it
checks only what the chart reads (the endpoints' names and ports, the dashboard port), the plain keys and no merge key
``<<`` at any depth: HARP checks the rest when it starts. A value of an older chart (``harp.settings``, ``settings``,
``harp.container``, ``endpoints``, ``service.port``, see :ref:`the upgrade notes <upgrading-0-15>`) fails rendering,
naming the value that replaces it.
The schema is the guard on the security contexts:
``--skip-schema-validation``, or a Helm that ignores the schema, bypasses it, and Pod Security Admission (a ``restricted``
namespace label) is then the only check left. The values and their defaults:

.. literalinclude:: ../../misc/helm/charts/harp-proxy/values.yaml
    :language: yaml
