.. _upgrading-0-16:

Upgrading to 0.16
=================

Dashboard
:::::::::

- **Dashboard API errors have one body**: clients of the dashboard API reading the previous plain text or ``{"error"}``
  bodies must read ``{"status", "code", "message"}``. A ``401`` is this JSON on every path of the dashboard port, pages
  included. See :ref:`API errors <dashboard-api-errors>`.

- **"No score" is** ``null`` **in the overview answers**: clients of ``GET /api/overview`` and
  ``/api/overview/summary`` must handle ``null`` in ``meanTpdex``, ``tpdex.mean`` and ``tpdex.data[].value``, sent when no
  transaction of the range, or of the hour, has a TPDEX; 100 was sent before. ``meanTpdex``, of the range and of each
  bucket, is a number on PostgreSQL too, where it was a string.

Storage
:::::::

- **PostgreSQL sessions run in UTC**: HARP was meant to set this and did not, so with a server, database or role whose
  ``timezone`` is not UTC, the overview graphs missed traffic and scores. Stored data does not change and reads the
  same instants. HARP now sends ``timezone`` as a start-up parameter when it connects. PgBouncer accepts it. A pooler
  or proxy that refuses it would make HARP fail to connect: configure it to accept or ignore ``timezone``, or connect
  to PostgreSQL directly. Where it is ignored (PgBouncer's ``ignore_startup_parameters`` included), set it on HARP's
  role: ``ALTER ROLE <role> SET timezone = 'UTC'``. Behind PgBouncer ignoring it, then run ``RECONNECT``
  on PgBouncer and restart HARP: either alone is not enough.

- **A migration drops redundant unique constraints on PostgreSQL**: ``<table>_id_key`` on 8 tables, and
  ``_tag_values_uc``. It briefly locks these tables. In a database restored from a dump, the foreign keys depend on these
  constraints: the migration creates them again, and PostgreSQL then checks every row of ``messages`` and of the tables
  linking transactions to tags and flags, which takes longer on a large database.

Sentry
::::::

- **Tracing is off by default**: every request was traced. To keep it so, set ``sentry.traces_sample_rate: 1``. See
  :doc:`Sentry </apps/contrib/sentry/index>`.
- **An unusable** ``sentry.dsn`` **is refused**: a DSN that is malformed, or set without the ``sentry`` extra, stops
  any command that enables the Sentry application (``applications:`` or ``--enable``), ``harp-proxy db:migrate``
  included, which exits with code 1 where it exited with 0.

.. _upgrading-0-15-1:

Upgrading to 0.15.1
===================

Proxy
:::::

- **A control character in a request header is answered 400**: a header value holding a control character other than a
  tab was answered ``500``, or accepted when HARP did not forward the header or ``httpx.AsyncHTTPTransport`` let it
  through. It is now answered ``400``, naming the header, and nothing is sent upstream. So is a header name that is not
  a token (``x(``). A path too long once percent-encoded is answered ``414`` instead of ``500``. A request with an
  unreadable ``Range`` header goes to the upstream instead of being answered ``500``. None of these, nor any error
  raised before the request is sent, counts against the upstream's liveness any more.

- **Query strings are forwarded as received**: a query no rule wrote to now reaches the upstream byte for byte, where
  it was decoded and encoded again (``a=x,y`` was sent as ``a=x%2Cy``). Check three things:

  - Rules reading ``request.query`` see it decoded, the upstream receives it raw, and the two can differ, on ``;``
    above all. A rule that denies on, strips or defaults a query parameter should start with
    ``request.query = request.query.copy()``, which forces the encoding: a call which changes nothing, such as ``pop``
    of a name the rule does not see, is not a write.
  - ``on_remote_request`` and ``on_remote_response`` patterns that match a query string now see it as spelled by the
    client.
  - The HTTP cache keeps different spellings of a query apart (``a=x,y`` and ``a=x%2Cy``), for lookup, invalidation
    and ``PURGE`` alike. An entry stored under a re-encoded query is missed once and fetched again.

  See :ref:`query string <proxy-query-string>`.

- **The** ``Expect`` **header is no longer forwarded upstream**, whatever its value, one set by a rule included: HARP
  reads the whole request body before it sends the request. Check upstreams and rules that rely on it. See
  :ref:`buffering and streaming <proxy-buffering-and-streaming>`.

- **A large request body sent to a slow upstream can now be cut**: with the default (aiohttp) transport,
  ``http_client.timeout`` (30 seconds by default) now bounds every wait for the upstream's response head, while the
  upstream takes no more of the request body and once the request is written. Whatever the upstream sends, an interim
  (``1xx``) response included, restarts it. Before, nothing bounded the wait while the body was being written, nor after
  an interim response. Past it, HARP answers ``504``, which counts against the upstream's liveness like any network
  error. On Linux, the wait also starts again each time the upstream's system acknowledges some of the body, so an
  upstream that reads, in each timeout, less than its receive buffer holds can be cut, as can one whose system holds the
  whole body and which takes longer than the timeout to read the rest and answer. Raise ``http_client.timeout`` for slow
  upstreams. See :doc:`/apps/http_client/index`.

- **A client still sending its request body after HARP has answered is disconnected** after the keep-alive timeout
  (5 seconds), over HTTP/2 once its connection has no other request in progress. See
  :ref:`client write timeout <proxy-client-write-timeout>`.

- **Upstreams are only asked for gzip and deflate**: the ``Accept-Encoding`` sent upstream holds the codings the client
  accepts among those, or ``identity`` when it accepts neither (``br`` alone, say), even if an ``on_request`` rule set
  another. A response in a coding HARP cannot decode (``br``, ``zstd``, ``compress``) now reaches the client, and the
  ``on_response`` rules, with its ``Content-Encoding``, and is recorded encoded. See
  :ref:`content codings <proxy-content-codings>`.

- **A response header sent on several lines reaches the client on every line**, where only its last value was kept, or
  the values came joined into one line with the HTTP cache. Check ``on_response`` rules: ``response.headers[name]``,
  ``.get(name)`` and a loop over ``.items()`` or ``.values()`` read such a header as its lines joined with ``", "``, and
  assigning the name replaces every line by one. To work on the lines, and always for ``Set-Cookie``, use
  ``response.headers.getall(name)`` or ``.multi_items()``. See
  :ref:`repeated response headers <proxy-repeated-response-headers>` and :doc:`/apps/rules/on_response`.

.. _upgrading-0-15:

Upgrading to 0.15
=================

Proxy
:::::

- **Request bodies over 32 MiB are refused**: ``proxy.max_request_body_size`` now defaults to ``32MiB`` instead of no
  limit, and a larger body is answered ``413`` and never forwarded. To accept larger bodies, set the cap (globally or
  per endpoint), and raise ``proxy.request_body_budget`` to at least twice the largest cap, or HARP refuses to start.
  ``proxy.max_request_body_size: unlimited`` (or ``null`` in YAML) removes the per-request cap, from YAML, ``--set`` and
  ``HARP_PROXY__MAX_REQUEST_BODY_SIZE``; bodies are still bounded by half of ``proxy.request_body_budget`` (``413``
  above it). An endpoint's ``null`` keeps the global cap, an endpoint's ``unlimited`` lifts it.
- **Request bodies share a memory budget**: the bytes of request bodies held in memory by all requests in flight are
  bounded by the new ``proxy.request_body_budget`` (``128MiB`` by default). A request whose body does not fit in what
  is left is answered ``503`` with ``Retry-After`` and ``Connection: close``. When its declared ``Content-Length``
  does not fit, the answer is immediate and nothing is recorded; when the body runs over the budget while it is read,
  its transaction is recorded with the ``over-budget-request-body`` marker. Under bursts of large uploads, expect some ``503``; raise the budget
  if your memory allows. A body whose two copies exceed the whole budget (possible only with the cap removed) gets
  ``413`` instead. See :ref:`request body budget <proxy-request-body-budget>`.
- **One client holds a share of the request body budget**: the new ``proxy.request_body_budget_client_share`` (``25``
  percent by default) caps what the bodies of one client hold together; a request that takes its client over it gets
  ``503`` with ``Retry-After`` while other clients are still admitted. A client's only body in flight is not held to the
  share, only to the cap and the budget: with the defaults, one client's single 32 MiB body is held twice in memory,
  64 MiB, half of the 128 MiB budget, and a second body of that client is refused while it lasts. The client is the peer
  address, or the forwarded one when the peer is in ``proxy.trusted_proxies``: behind an ingress or load balancer not
  listed there, all clients count as one. List its addresses in ``proxy.trusted_proxies`` (on Kubernetes, the ingress
  controller pods' address range), or set the share to ``100`` to rely on the budget alone.
- A request body refused with ``413`` midway now gets ``Connection: close``, as one refused on its declared length
  already did.

Rules
:::::

- **Endpoint-scoped remote rules now run with the HTTP cache on** (the default). ``on_remote_request`` and
  ``on_remote_response`` rules under an endpoint never ran when the cache was on, as the request sent upstream lost its
  endpoint; they now run on a cache miss and on a revalidation, never on a hit. Behind the cache, headers such a rule
  adds now reach the upstream, and a response it changes (``Cache-Control`` for instance) is stored with the change and
  served on later hits: cached responses may differ from what you saw before. Rule metrics and logs name the
  endpoint instead of ``unknown``.

Docker image
::::::::::::

- **The image has no package manager**: ``apt``, ``dpkg``, ``perl``, the ``util-linux`` tools (``mount``, ``su``,
  ``uuidgen``...) and ``login`` are removed, as are the ``curses`` and ``tkinter`` Python modules. A derived image with
  ``RUN apt-get install ...`` fails to build: install what you need in a build stage and copy it, or build on another
  base. See :doc:`/start/docker`.
- **The health check probes the dashboard port**: it fetches ``/healthz`` on ``4080``, so a container started with
  ``--disable dashboard`` is reported ``unhealthy`` until you override the check to probe an endpoint port. See
  :ref:`docker-health-check`.

Helm chart
::::::::::

- **The bundled PostgreSQL is the chart's own**: the Bitnami ``postgresql`` subchart is gone (its images are no longer
  published), and ``postgresql.enabled: true`` now deploys the official ``postgres`` image, which HARP uses for its
  storage with no other setting. The Bitnami values (``postgresql.auth.password``, ``postgresql.primary.*``,
  ``postgresql.service.ports.postgresql`` and the rest) are ignored, and refused with ``postgresql.enabled: true``: the
  values are now ``postgresql.image``, ``postgresql.auth`` (``username``, ``database``, ``existingSecret``,
  ``existingSecretPasswordKey``), ``postgresql.persistence``, ``postgresql.resources``,
  ``postgresql.podSecurityContext`` and ``postgresql.securityContext``. See :doc:`/start/helm`.

  HARP never used the Bitnami database unless you pointed ``storage.url`` at it yourself. If you did, dump it with
  ``pg_dump`` before upgrading, upgrade, then restore the dump into the new database with ``pg_restore``, HARP stopped
  (``kubectl scale deploy/<release>-harp-proxy --replicas 0``). The new database's resources end in ``-database``
  (``<HARP fullname>-database``, its volume ``data-<HARP fullname>-database-0``; HARP's fullname is
  ``<release>-harp-proxy``, or the release name alone when it contains ``harp-proxy``, cut to 43 characters), a name the
  subchart never gave by default: the upgrade removes the Bitnami Secret, Services and StatefulSet, and leaves the
  Bitnami volume (``data-<release>-postgresql-0``) untouched. Delete it once you no longer need it, after the restore:

  .. code:: shell

      kubectl delete pvc -l app.kubernetes.io/instance=<release>,app.kubernetes.io/name=postgresql

  That is the default naming. Adjust it if you changed the Bitnami names:

  - the Bitnami resources are named ``<release>-postgresql``, or the release name itself when it contains
    ``postgresql`` (volume ``data-<release>-0``), or the value of ``postgresql.fullnameOverride`` (volume
    ``data-<that value>-0``), or ``<release>-<nameOverride>`` with ``postgresql.nameOverride`` (volume
    ``data-<release>-<nameOverride>-0``; the release name alone when it contains the override);
  - the selector above matches nothing when ``postgresql.nameOverride`` was set, as the volume's
    ``app.kubernetes.io/name`` is then that value. List the release's volumes and pick the old one by name, the new one
    being ``data-<HARP fullname>-database-0``:
    ``kubectl get pvc -l app.kubernetes.io/instance=<release>``, then ``kubectl delete pvc <name>``.

  The new names collide with the Bitnami ones only when you gave the old ones the same ``-database`` ending: a release
  name containing ``postgresql`` and ending in ``-database`` that the new rule reproduces (HARP's fullname cut to 43
  characters, a trailing ``-`` dropped, plus ``-database``), or a
  ``postgresql.fullnameOverride`` or ``nameOverride`` that makes the Bitnami name equal the new one. Then set another
  ``fullnameOverride`` on HARP itself before upgrading: the new names change with it.

- **The HARP pod has default resources**: requests of ``250m`` CPU and ``192Mi`` memory, and a memory limit of
  ``512Mi``, instead of none (a ``BestEffort`` pod, evicted first under pressure). There is no CPU limit on purpose, as
  it throttles a proxy under bursts. Override ``resources`` as you need: values merge with the defaults, so set
  ``resources.requests.cpu`` and the like one by one, or ``resources: null`` to remove them all. Check that your nodes
  can schedule the requests (a pod over its memory limit is OOM-killed). To drop only the memory limit, keeping the
  other defaults: ``--set resources.limits.memory=null``. The bundled PostgreSQL's ``postgresql.resources`` is
  unchanged.

- **HARP's configuration moves to** ``config``, **your** ``harp.yaml`` **as is**: the chart writes it unchanged into
  its ConfigMap, and reads the endpoints (container ports, Services, network policy ports, notes) and the dashboard port
  (Service, probes, ``helm test``) from it. A value of 0.14 fails rendering, naming the value that replaces it. So
  ``helm upgrade --reuse-values`` from 0.14 always fails, as it keeps every value of 0.14, the chart's defaults
  included; ``--reset-then-reuse-values`` fails when you had set one of the values below. Move them as follows, then
  upgrade with your values file (not ``--reuse-values``).

  .. list-table::
      :header-rows: 1

      * - 0.14
        - 0.15
      * - ``harp.settings``
        - ``config``
      * - ``settings`` (undeclared alias)
        - ``config``
      * - ``endpoints[]`` (``name``, ``port``, ``url``, ``remote``)
        - ``config.proxy.endpoints[]``, the same keys (any of HARP's endpoint settings is accepted)
      * - ``endpoints[].serviceName``
        - ``services.<endpoint name>.name``
      * - ``service.port``
        - ``config.dashboard.port`` (the dashboard Service follows HARP's port)
      * - ``service.type``
        - ``service.type``, unchanged; ``services.<endpoint name>.type`` for an endpoint's Service
      * - ``harp.container`` (``command``, ``subcommand``, ``arguments``, ``env``)
        - ``container``, the same keys

  In 0.14, a ``harp.settings.proxy`` (or ``settings.proxy``) block replaced the ``proxy`` block the chart built from
  ``endpoints``: the ConfigMap held two ``proxy:`` keys and the YAML loader kept the last, so HARP served none of those
  endpoints, although the chart rendered their container ports and Services. In 0.15, ``config.proxy`` holds both, so
  the endpoints listed there are served. Helm merges ``config`` with the chart's default ``httpbin`` endpoint: a
  ``config`` without ``proxy.endpoints`` keeps it, ``config.proxy.endpoints: []`` removes it.

- **Request bodies over 32 MiB are refused**, HARP's new default (see above): the chart sets no size, so HARP's
  ``proxy.max_request_body_size`` (``32MiB``) and ``proxy.request_body_budget`` (``128MiB``) apply under the new
  ``512Mi`` memory limit. Rendering fails when twice a cap (``config.proxy.max_request_body_size`` or an endpoint's)
  exceeds the budget, which HARP would refuse at start, or when ``resources.limits.memory`` is under the budget plus
  ``200Mi``. To accept larger bodies, raise the three together:
  ``--set config.proxy.max_request_body_size=100MiB --set config.proxy.request_body_budget=256MiB --set
  resources.limits.memory=1Gi``. ``unlimited`` passes through to HARP unchanged: it removes the per-request cap;
  bodies are still bounded by half of ``config.proxy.request_body_budget``.

- **The default in-memory storage grows under steady traffic** until the pod reaches its memory limit and is
  restarted, losing what it recorded. It is for evaluation: use PostgreSQL for anything else, with
  ``postgresql.enabled`` or an external ``storage.url``. See :doc:`/start/helm`.

- **Values are checked against a schema**: an unknown key, which used to be ignored silently, a value of the wrong type
  or outside its choices now fails ``helm upgrade``, ``helm template`` and ``helm lint``; the error names the value. So
  does a security context weaker than the Pod Security Standards' restricted profile (``runAsNonRoot`` or
  ``allowPrivilegeEscalation: false`` removed, uid 0, a capability added back), for HARP and the bundled PostgreSQL.
  A key of ``config`` or ``config.proxy`` must be a plain identifier: a dotted key such as
  ``proxy.max_recorded_body_size``, which HARP used to expand, is refused, write it as a nested mapping under
  ``config.proxy``; so is the YAML merge key ``<<`` at any depth of ``config``, which HARP's loader merges. A numeric
  ``image.tag`` is refused too, as a number loses its leading zeros or turns into a float: ``--set image.tag=1950`` now
  fails, use ``--set-string image.tag=1950``. A null ``serviceAccount.automountServiceAccountToken`` now mounts no
  token.

- **No service account token is mounted by default**: HARP never calls the Kubernetes API, so
  ``serviceAccount.automountServiceAccountToken`` is ``false`` for the service account, the HARP pod and the ``helm
  test`` pod. A sidecar or init container you add that reads the token (to call the Kubernetes API) loses it: set
  ``--set serviceAccount.automountServiceAccountToken=true`` to restore it.

Slow clients
::::::::::::

- **A client too slow to take a response is cut**: a client that stops reading is cut after about 20 minutes with the
  defaults (``proxy.client_write_timeout``, 30 s, and ``proxy.min_response_body_rate``, 1 KiB/s), whatever the size of
  the response, and one reading slower than about 1.4 KiB/s over HTTP/1.1, or over HTTP/2 with a large flow control
  window, may be cut too: the connection is reset (HTTP/1.1) or the stream reset (HTTP/2) and the transaction is marked
  ``client-disconnected``. This applies to the
  dashboard too. Lower ``proxy.min_response_body_rate`` if your clients read responses slower than that, or if you
  raised the kernel's ``net.ipv4.tcp_wmem``. See :ref:`client write timeout <proxy-client-write-timeout>`.
- **A client reading in bursts can be cut where 0.14.1 served it**: a client limiting its own rate, such as
  ``curl --limit-rate``, takes what the kernel buffered for it (several MiB) in one burst, then pauses until its
  average falls back to its limit. It can be cut on a large body even when its average rate is above
  ``proxy.min_response_body_rate``. Raise ``proxy.client_write_timeout`` above its longest pause, or lower
  ``proxy.min_response_body_rate``.
- **A client that reads nothing no longer holds its connection**: HTTP/1.1 connections are reset when their response
  is cut, and a connection closed while it holds bytes its client did not take is reset after about 19 minutes with
  the defaults. A response the upstream breaks resets the connection too (HTTP/1.1 and HTTP/1.0), where 0.14.1 closed
  it.
- **A fast start no longer pays for a slow request body**: a client sending faster than
  ``proxy.min_request_body_rate`` gets ahead of it by ``proxy.client_read_timeout`` seconds at most, then is held to
  the rate again.

Server limits
:::::::::::::

- **HTTP/2 connections carry at most 32 concurrent streams**: ``http_server.http2_max_concurrent_streams``
  (Hypercorn's default was 100) bounds the memory one connection can hold. A client that honours the limit announced
  by the server queues its extra requests; raise the setting if a client multiplexes more than 32 requests on one
  connection. ``http_server.backlog`` sets the listen backlog (100, unchanged). Both live in the new ``http_server``
  application, loaded by default, and apply to every port the server opens: a configuration with an
  ``applications:`` list must add ``http_server`` to it to change them, as without the application its defaults apply.
  Hypercorn cannot cap the number of connections: see :ref:`http-server-limits`.

.. _upgrading-0-14:

Upgrading to 0.14
=================

Storage
:::::::

- **Transactions record their time to first byte**: a new ``transactions.ttfb`` column. On PostgreSQL the migration
  adds it (``harp-proxy db:migrate up head``, or at start with ``storage.migrate``); ``db:migrate down c5e8b2d41f73``
  drops it. SQLite files are never migrated: a file written by 0.13 is refused at start (``missing:
  transactions.ttfb``). It is a development database: delete the file (it is recreated at next start) or run
  ``harp-proxy db:reset``. Its transactions are lost. The recreated file also has the new
  ``trans_tag_values(value_id, transaction_id)`` index that speeds up tag filters. SQLite never builds it on an
  existing file, and does not notice it missing: a file that already has the 0.14 columns (a development build) needs
  ``harp-proxy db:reset`` to get it.

- **Transactions record the forwarded request**: a new ``forwarded-request`` message holds the headers sent upstream,
  and ``messages.kind`` is widened to 20 characters. On PostgreSQL the migration widens it (``harp-proxy db:migrate up
  head``, or at start with ``storage.migrate``). ``harp-proxy db:migrate down f2c6a9d85b14`` narrows it back and
  **deletes the forwarded messages** recorded since: the other messages stay. SQLite files are never migrated: see the
  previous point.

- **Headers a rule removes are now stored**: the ``request`` message holds the headers as the client sent them, not as
  they are after the ``on_request`` rules. A client header that a rule deletes (a key swapped for upstream
  credentials) used to be absent from storage and is now recorded, in clear unless redacted. Add its name to
  ``transaction.redaction.headers`` in a rule. See :doc:`/apps/storage/redaction`.

- **Headers an ``on_remote_request`` rule adds are stored in clear**: the ``forwarded-request`` message holds the
  headers sent upstream, redacted only for the default names (``Authorization``, ``Proxy-Authorization``, ``Cookie``
  and ``Set-Cookie``) and those in ``transaction.redaction.headers``. A custom header such as ``X-Api-Key`` that a rule
  adds is recorded as is. ``on_remote_*`` scripts have no transaction, so declare the name from an ``on_request`` rule:
  ``transaction.redaction.headers.add("X-Api-Key")``. Only new traffic is redacted.

- **Transactions record the remote that served them**: a new indexed ``transactions.x_remote`` column, ``NULL`` on
  existing rows. Same upgrade path as above: the PostgreSQL migration adds it, and ``db:migrate down e4b8a60d3f19``
  drops it. Building the index locks writes to ``transactions`` while the migration runs: run it off peak. A SQLite
  file written before it is refused at start (``missing: transactions.x_remote``): delete it or run
  ``harp-proxy db:reset``.

- **MySQL and MariaDB are removed**: the ``mysql`` extra and the ``aiomysql`` driver are gone, and a
  ``mysql://``, ``mysql+aiomysql://`` or ``mariadb://`` ``storage.url`` refuses to start with an error naming
  PostgreSQL. To move an existing database, use `pgloader <https://pgloader.readthedocs.io/>`_. This recipe is
  documented, not tested: try it on a copy first.

  Preconditions:

  - The MySQL database is at the 0.13 schema head (run 0.13 once with ``storage.migrate`` on, or
    ``harp-proxy db:migrate up head``).
  - HARP is stopped during the copy, so nothing writes to either database.
  - The PostgreSQL schema exists: start the new HARP once on the empty PostgreSQL database, then stop it.
  - ``INTO`` points only at the database you just created and HARP initialised, never at one in service:
    ``truncate`` below empties every HARP table of the target. It is needed, because the first start already wrote
    the ``anonymous`` user, the dashboard users and the janitor metrics.
  - The role pgloader connects with is the one that owns HARP's tables (the one in ``storage.url``). No superuser
    is needed: in data-only mode pgloader drops the target's foreign keys, truncates every loaded table in one
    statement, copies the rows, then recreates the keys.

  Save this as ``harp.load``, with your own hosts and names:

  .. code-block:: text

      LOAD DATABASE
          FROM mysql://harp@mysql-host/harp
          INTO postgresql://harp@postgres-host/harp

      WITH data only, truncate, reset sequences

      SET MySQL PARAMETERS time_zone = '"+00:00"'
      SET PostgreSQL PARAMETERS timezone to 'UTC'

      EXCLUDING TABLE NAMES MATCHING 'alembic_version'

      ALTER SCHEMA 'harp' RENAME TO 'public';

  ``data only`` copies rows into the tables HARP created. ``reset sequences`` moves the sequences of the
  autoincrement keys (``messages``, ``metrics``, ``users``, ``trans_user_flags``, ``tags`` and ``tag_values``) past
  the copied rows, so new rows do not collide. Both time zones are pinned to UTC, so timestamps are copied
  unshifted. The doubled quotes in the MySQL value are deliberate: pgloader strips the outer pair and sends
  ``set time_zone = "+00:00";``. ``alembic_version`` is excluded because the new HARP already recorded its own
  revision.

  pgloader loads a MySQL database into a PostgreSQL schema named after it: the ``ALTER SCHEMA`` line sends it to
  ``public``, where HARP looks. The name in ``ALTER SCHEMA '<name>'`` must equal the MySQL database name in
  ``FROM`` (the last ``harp`` of ``mysql://harp@mysql-host/harp``); the user names and hosts are independent.

  Keep passwords out of the command line, the process list and the load file: the urls above carry none, and
  pgloader reads them from ``MYSQL_PWD`` and ``PGPASSWORD``. In bash, prompt for them, then run it:

  .. code-block:: shell-session

      $ IFS= read -rsp 'MySQL password: ' MYSQL_PWD; echo
      $ IFS= read -rsp 'PostgreSQL password: ' PGPASSWORD; echo
      $ export MYSQL_PWD PGPASSWORD
      $ pgloader harp.load
      $ unset MYSQL_PWD PGPASSWORD

  Check that pgloader's summary shows 0 errors. If anything failed, drop the PostgreSQL database and start again
  from an empty one: a failed run can leave the foreign keys dropped. When it is clean, point ``storage.url`` at
  the PostgreSQL database.

Upstream requests
:::::::::::::::::

- **The aiohttp transport is the default** for requests sent to the remote, and the proxy runs on uvloop (the asyncio
  loop on Windows). The transport refuses at startup what it cannot honour, instead of ignoring it: ``retries`` above
  0, ``max_keepalive_connections``, a ``verify`` that is not a boolean (a CA path), ``http2``, ``cert``, ``proxy``,
  ``uds``, ``local_address``, ``socket_options`` and ``trust_env``. The error names the way back. To keep httpx and
  these settings, set ``http_client.transport.type: httpx.AsyncHTTPTransport``. Otherwise, remove the setting, or for a
  private CA set ``SSL_CERT_FILE`` or ``SSL_CERT_DIR`` (both are honoured). The ``write`` timeout is not applied and
  the upstream connection is HTTP/1.1 only. Parsing is stricter: a response with both ``Content-Length`` and
  ``Transfer-Encoding``, or a 204 with a body, answers 502.
- **The upstream timeout applies again when the HTTP cache is on** (the default). ``http_client.timeout`` (30 seconds
  by default) is now enforced on upstream requests, as it is without the cache. It bounds connecting and each wait for
  data, not the whole response: an upstream that takes longer than that to connect, or stays silent that long while
  answering, which worked since 0.10, now answers 504. Raise ``http_client.timeout`` if you rely on slower upstreams.

Logging
:::::::

- **The Docker image logs JSON**: it sets ``LOGGING_FORMAT=json``. Besides your log tooling now parsing JSON lines,
  the dashboard password generated at each start (when ``dashboard.auth`` is not configured) is written in the ``Dashboard login`` line, so it appears
  in whatever collects the container's logs. Restrict who can read them, or choose your own users with
  ``dashboard.auth``. Set ``LOGGING_FORMAT=pretty`` to get the previous output. An unknown ``LOGGING_FORMAT`` now
  refuses to start.
- **The server access log is structured**: it replaces hypercorn's line with a record holding ``method``, ``path``,
  ``status``, ``duration_ms``, ``client``, ``user_agent``, ``transaction`` and ``client_request_id``. The query string
  and the ``Referer`` are no longer logged. Parsers of the old line must change. See :doc:`logging`.

Update check
::::::::::::

- **HARP checks PyPI for new releases by default**: the ``update_check`` application sends one anonymous request a
  day and logs when a newer stable release exists. To turn it off, set ``update_check.enabled: false`` or the
  ``HARP_NO_UPDATE_CHECK=1`` environment variable. See :doc:`update-check`.

Metrics
:::::::

- **Every metric name now starts with** ``harp_``. Dashboards and alerts built on the old names stop matching. The
  rename depends on the kind of series:

  - Counter families ``controller_*_count``, ``remote_*_count`` and ``rules_failures_count`` lose ``_count``: their
    series ``*_count_total`` and ``*_count_created`` become ``harp_*_total`` and ``harp_*_created``. For example
    ``controller_requests_count_total`` is now ``harp_controller_requests_total`` and
    ``controller_requests_count_created`` is now ``harp_controller_requests_created``. The same goes for
    ``controller_responses``, ``controller_exceptions``, ``remote_requests``, ``remote_responses``,
    ``remote_exceptions`` and ``rules_failures_count`` (``harp_rules_failures_total``).
  - Histogram series (``*_time_count``, ``*_time_sum``, ``*_time_bucket``, ``*_time_created``) and gauges only gain the
    prefix: ``controller_requests_time_count`` is now ``harp_controller_requests_time_count`` (not
    ``harp_controller_requests_time_total``), and ``controller_requests_in_progress`` is now
    ``harp_controller_requests_in_progress``. Same for ``remote_*``.
  - ``dropped_total`` becomes ``harp_dropped_total`` and ``async_worker_queue_backlog`` becomes
    ``harp_async_worker_queue_backlog``. ``storage_transactions``, ``storage_messages``, ``storage_blobs`` and
    ``storage_blobs_orphans`` gain the prefix.
  - ``harp`` (the state enum) becomes ``harp_state``. The enum's label is named after the metric, so the selector
    ``harp{harp="up"}`` becomes ``harp_state{harp_state="up"}``.

  See :doc:`prometheus`.

.. _upgrading-0-13:

Upgrading to 0.13
=================

Storage
:::::::

- **MySQL and MariaDB are unsupported**: they are no longer tested in CI, get no fixes, and their code is removed
  in 0.14. A pip-installed HARP with the ``mysql`` extra still logs a warning at boot when ``storage.url``
  points to one of them. The 0.13 Docker image no longer includes the MySQL driver and has no pip, so with it a MySQL
  or MariaDB ``storage.url``
  **refuses to start**. Migrate to PostgreSQL before upgrading the image, stay on the 0.12 image until you have, or
  build a derived image that installs the ``mysql`` extra in a build stage. Migrate before 0.14 in any case: PostgreSQL
  is the only database supported in production. See :doc:`the storage page </apps/storage/index>`.

Metrics
:::::::

- With the ``metrics`` application enabled, ``/.prometheus/metrics`` is no longer answered on the proxy
  ports: the request is proxied to the upstream like any other. Metrics are served on ``/metrics`` by the
  dashboard port, behind its authentication, and on ``dashboard.metrics_port`` when set. Point your scrape
  configuration at one of them. See :doc:`prometheus`.
- The ASGI-level metric families disappear with the middleware that produced them: ``requests_count``,
  ``requests_time``, ``requests_in_progress``, ``responses_count`` and ``exceptions_count``. Dashboards and
  alerts built on them stop matching: use the ``controller_*`` families instead (``controller_requests_count``,
  ``controller_requests_time``, ``controller_requests_in_progress``, ``controller_responses_count``,
  ``controller_exceptions_count``).
- Exception metrics lose their unbounded labels: ``path`` on ``controller_exceptions_count`` and ``url`` on
  ``remote_exceptions_count`` are removed (they grew the series count with every distinct path or query string).
  Aggregate queries still work; any ``by (path)`` or ``by (url)`` grouping, or matcher on these labels, stops
  matching. The remaining labels are listed in :doc:`prometheus`.

Rules
:::::

``on_request`` and ``on_response`` rules match a normalised request path, see :doc:`/apps/rules/patterns`. The proxy
still forwards the target unchanged. Compared to 0.12:

- Empty segments are dropped: a pattern containing ``//`` (``GET /api//admin``) no longer matches anything, write
  ``GET /api/admin``. Requests for ``/api//admin`` now match ``GET /api/admin``.
- ``;`` parameters are dropped: a pattern containing ``;`` no longer matches. Requests for ``/admin;x=1`` now match
  ``GET /admin``.
- A final slash is kept once: ``/admin//`` and ``/admin/;x`` are matched as ``/admin/``, so ``GET /admin/*`` keeps
  matching them. An ``on_request`` or ``on_response`` pattern whose path has no wildcard now also matches the path
  with its final slash removed, whatever its method part: ``GET /admin`` and ``* /admin`` match ``/admin/`` too.
  Endpoint patterns and ``on_remote_*`` levels are not concerned. To deny a path and everything under it, write
  ``GET /admin*``.
- Empty segments are gone before matching, so a wildcard no longer matches one: ``GET /*/users`` no longer matches
  ``//users``.
- ``%2F`` (any case) stays encoded in the path, and rules are also matched against a second form with ``%2F`` read as
  ``/``. A non-deny rule written for ``GET /a/b`` now also fires for ``/a%2Fb``, and a rule fires once per request.
- ``on_remote_request`` and ``on_remote_response`` rules still match the raw path sent to the remote endpoint, none of
  the above applies to them.
- Not normalised, a deny rule has to account for them: double-encoded escapes (``%252F``), ``%3B`` read as ``;``,
  ``%00``, ``%5C`` and backslashes, and case (patterns are case sensitive).

Redis blob storage
::::::::::::::::::

- Blobs are now stored under the ``harp:blob:`` key prefix, so the janitor only ever lists, sweeps and counts those
  keys: other applications can share the Redis database. Nothing to do to keep working: a blob stored by an earlier
  version is still found under its bare id (40 lowercase hexadecimal characters for a blob, the shape blob ids still
  have; 64 for an HTTP cache entry written by 0.12). Any other id is only looked up under the prefix. Residue: a
  string key of another application, named with 40 or 64 lowercase hexadecimal characters and containing a newline, is
  still readable through ``/api/blobs/<id>``. A proxy client can also make the cache delete the bare key
  ``sha256(<url>)`` with an unsafe request to that URL: a foreign key is only at risk if another application names its
  keys by the same sha256. This is unchanged from before.
- Those older blobs are never listed again: the janitor does not sweep them (orphans among them stay) and the
  ``storage_blobs`` metrics do not count them, and HTTP cache entries written before the upgrade are not expired by
  their TTL. They are not copied either. Nothing removes these bare keys on its own: only an explicit deletion of that
  exact id does. To reclaim them once the cache is warm again:

  - On a Redis database dedicated to HARP, flush it. The cache refills, but message bodies still stored in the SQL
    database lose their blobs.
  - On a shared database, delete a bare key only if its value starts with a content-type line HARP writes (for example
    ``cache/meta`` or ``http/headers``, followed by a newline). Never delete by name shape alone: it can match other
    applications' keys. Keep the 40-character blobs that stored messages still reference.

Dashboard authentication
::::::::::::::::::::::::

- passlib is no longer a dependency. ``dashboard.auth.algorithm`` accepts ``pbkdf2_sha256`` (default), ``argon2``
  (needs ``harp-proxy[argon2]``) and ``plaintext`` (tests only, logs a warning at every start). Any other value
  (``bcrypt``, ``md5_crypt``, ``sha512_crypt``, ...) makes the configuration invalid, and HARP refuses to start with a
  message listing the accepted ones: hash the passwords again with ``pbkdf2_sha256`` or ``argon2``, see
  :doc:`/apps/dashboard/index`.
- Existing ``pbkdf2_sha256`` hashes (``$pbkdf2-sha256$...``, made by passlib) keep working as they are, no rehash.
- Hashes created by HARP now use 600000 PBKDF2 rounds (passlib's default was 29000), so a login costs more CPU.
  Successful logins are cached for a minute.

.. _upgrading-0-12:

Upgrading to 0.12
=================

What changes for an operator going from 0.11 to 0.12. The full list is in the
:doc:`changelog </changelogs/index>`; this page keeps what can change a running deployment.

Before you upgrade
::::::::::::::::::

**Back up the database first.** HARP 0.12 changes the storage schema. On PostgreSQL and MySQL, the way
back to 0.11 is :ref:`a down migration <upgrading-0-12-rollback>`.

- **SQLite**: a file written by 0.11 is not migrated, and 0.12 refuses to start on it. Delete the file
  (it is recreated at next start) or run ``harp-proxy db:reset``. Its transactions are lost: export
  what you need before.
- **PostgreSQL and MySQL**: migrations run at boot by default, so starting 0.12 is enough. With
  ``storage.migrate: false``, run ``harp-proxy db:migrate up head`` **before** starting the new version.
  See :doc:`migrations` and :doc:`the storage page </apps/storage/index>`.
- **Drivers**: PostgreSQL and MySQL drivers are extras. Install ``harp-proxy[postgresql]`` or
  ``harp-proxy[mysql]``, or startup fails naming the extra. ``mysql+asyncmy://`` urls are refused: use
  ``mysql+aiomysql://``.
- **MySQL and MariaDB are deprecated**: they keep working and stay tested in CI, but have no production
  support and no performance commitment, and will be removed in a future version (not decided). HARP logs a
  warning at boot for them. PostgreSQL is the only production-supported database; SQLite is for development
  only. See :doc:`the storage page </apps/storage/index>`.
- **Applications list**: an ``applications:`` list in your configuration now replaces the default set
  (it used to be ignored). List every application you need, including dependencies such as ``proxy``
  for ``storage``, or remove the key.

.. _upgrading-0-12-rollback:

Rolling back to 0.11
::::::::::::::::::::

On PostgreSQL and MySQL, 0.12 records a new schema revision, ``c5e8b2d41f73``, which 0.11 does not know: a
0.11 started with ``storage.migrate: true`` fails at startup with ``Can't locate revision identified by
'c5e8b2d41f73'``. Before reinstalling 0.11, run this with 0.12:

.. code-block:: shell

    harp-proxy db:migrate down a1c7f3b52e04

It drops the ``transactions.markers`` column, so the markers of recorded transactions are lost, and nothing
else. ``a1c7f3b52e04`` is the revision 0.11 expects. See :doc:`migrations`.

SQLite never runs migrations, so there is nothing to undo there: restore your backup of the file.

Behaviour changes
:::::::::::::::::

Request and response bodies
---------------------------

- Response bodies are **streamed** to the client as they arrive. A transaction ends once the body is
  sent, so its duration and :doc:`TPDEX </user/performances>` now include the transfer to the client:
  expect longer figures for large bodies and slow clients.
- At most ``proxy.max_recorded_body_size`` (1 MiB) of a body is recorded, request or response. A longer
  one is forwarded whole but recorded truncated (``truncated-request-body``,
  ``truncated-response-body`` markers), and a truncated response is not stored in the HTTP cache.
  Raise the setting if you need more recorded.
- A client silent for longer than ``proxy.client_read_timeout`` (30 s) while sending a body, or sending
  below ``proxy.min_request_body_rate`` (1 KiB/s after 10 s), is answered ``408`` and its request is
  never forwarded upstream. Set ``min_request_body_rate`` to ``0`` to disable the rate check. See
  :ref:`proxy-buffering-and-streaming`.

Upstreams
---------

- Credentials in an endpoint url (``https://user:password@host/``) no longer appear in the ``Host``
  header. An ``Authorization`` header set by the client or a rule now takes precedence over them; 0.11
  replaced it with ``Authorization: Basic``. If you relied on url credentials overriding client
  authentication, check those endpoints.
- With the http cache, a successful (2xx or 3xx) ``POST``, ``PUT``, ``PATCH`` or ``DELETE`` invalidates
  the stored responses for its target and its same-host ``Location`` / ``Content-Location`` urls. Expect
  more requests to reach your upstreams after writes.
- The TLS trust store is certifi 2026.10.19 or later, which also drops roots Mozilla removed since
  2025.10 (DigiCert Global Root CA, DigiCert High Assurance EV, Entrust and AffirmTrust among them). An
  upstream whose chain ends only at one of them now fails TLS verification.

Proxy
-----

- ``proxy.tags.max_value_length`` above 255 or ``proxy.tags.max_name_length`` above 64 now fails at
  startup: they are the widths of the storage columns. Set them to 255 and 64 or lower (the old
  ``max_value_length`` default of 256 failed to store on PostgreSQL). A tag over the bound is still
  dropped.

Storage
-------

- SQLite enforces foreign keys: retention now also deletes the messages and tags of the transactions
  it removes, and the orphan sweep frees their blobs. A database that kept those rows will shrink.
- The dashboard transaction search matches substrings on every backend. On MySQL and MariaDB it used
  to match word prefixes, so it can return more transactions.
- Load shedding engages only under sustained backlog: bodies, messages, then whole transactions stop
  being recorded once the storage queue has stayed at or above 100, 1,000 or 10,000 jobs for 2
  seconds, and recording resumes as soon as it drains. Short bursts are recorded in full. Above the
  :ref:`recording capacity <storage-recording-capacity>`, expect ``shed-bodies`` and
  ``shed-messages`` markers. ``async_worker_queue_backlog`` now reports 0, not 1, for an empty queue.
- File SQLite storage runs in WAL mode and adds ``-wal`` and ``-shm`` files next to the database:
  keep them together when copying or backing up.

Dashboard
---------

- **The dashboard now requires a login by default.** Without ``dashboard.auth``, HARP generates a random
  password for the ``admin`` user at each start and logs it once, in a ``Dashboard login`` line. It changes
  at every start and is nowhere else: not in the settings, the storage or any other log line.
- To pick your own users, configure ``dashboard.auth`` (``type: basic``): nothing is generated then, and
  nothing changes for deployments that already did.
- To keep the previous behaviour, set ``dashboard.auth.type: none`` (``--set dashboard.auth.type=none``).
  The dashboard is then open to anyone who can reach its port, and exposes the proxied traffic: HARP logs a
  warning at every start. Only do it behind a network boundary you trust.
- Scrapers, health checks or scripts calling the dashboard port (``/metrics``, ``/api/...``) must send the
  credentials, or use ``dashboard.metrics_port`` for Prometheus. See :doc:`/apps/dashboard/index`.

Known issue
-----------

- With the http cache stored in the same SQL database as the transactions (the default), a stalled
  database stalls proxied requests too: each cache read waits for the connection pool timeout (30 s),
  and some requests wait until the database is back. Recording sheds as documented, but traffic is
  slowed by the cache. If your database may stall and you can do without caching, disable the cache
  (``--disable http_cache``). Tracked in `#1352 <https://github.com/msqd/harp/issues/1352>`_. 0.11 behaves
  the same.

Logging
-------

- Event dispatches are logged at ``debug`` instead of ``info``: log filters or alerts built on those
  lines stop matching.

.. _upgrading-0-11:

Upgrading to 0.11
=================

From 0.10. The full list is in the :doc:`0.11.0 </changelogs/0.11.0>` and :doc:`0.11.1 </changelogs/0.11.1>` changelogs.
Go to 0.11.1 rather than 0.11.0: it carries the security changes below.

Configuration
:::::::::::::

- **The HTTP cache expires entries**: ``http_cache.storage.ttl`` did nothing before, and now expires entries, with a
  default of ``86400`` (24 hours). Set it to ``null`` to disable expiry. ``check_ttl_every`` throttles the sweep, which
  runs in the background.
- **Cache options are configurable again**: ``http_cache.policy.options`` sets ``shared``, ``supported_methods`` and
  ``allow_stale``. A ``cache_options`` mapping under ``http_cache.policy`` now fails at startup, naming
  ``http_cache.policy.options``.
- **The janitor has settings**: ``janitor.period``, ``janitor.old_after`` and ``janitor.enabled`` replace the hardcoded
  sweep period and retention.
- **The dashboard requires authentication by default** (0.11.1). Without ``dashboard.auth``, HARP generates a random
  password for the ``admin`` user at each start and logs it once (the ``Dashboard login`` line, in ``docker logs`` for
  a container). Configure ``dashboard.auth`` (``type: basic``) to choose your users, or set
  ``dashboard.auth.type: none`` to keep the open dashboard (HARP then logs a warning at every start). Scripts calling
  the dashboard port must send the credentials.

CLI
:::

- No change.

Storage
:::::::

- No schema change: the revision is still ``a1c7f3b52e04``, the one 0.10 recorded.
- Storage urls holding ``%`` (unix socket ``host=``, encoded passwords) now migrate (0.11.1).

Behaviour changes
:::::::::::::::::

- **The proxy refuses more path forms** (0.11.1, answered 400): dot segments written as ``..;``, double-encoded,
  overlong UTF-8, NUL-terminated or fullwidth.
- **Upstream cookies are never stored in the shared HTTP client** (0.11.1): a ``Set-Cookie`` from one client's upstream
  session was replayed to other clients.
- **The dashboard serves captured bodies as attachments** (0.11.1), and sends ``nosniff``, ``X-Frame-Options: DENY`` and
  a ``Content-Security-Policy`` on every response.
- **The TLS trust store changed** (0.11.1): ``certifi`` 2026.10.19 or later drops roots Mozilla removed since 2025.10
  (DigiCert Global Root CA, DigiCert High Assurance EV, Entrust and AffirmTrust among them). An upstream whose chain
  ends only at one of them now fails TLS verification.
- **Importing** ``harp`` **no longer configures logging**: embedders configure it themselves. The ``harp-proxy``
  command still does.

Docker image
::::::::::::

- Python 3.13, as in 0.10, entrypoint and default ``CMD`` unchanged. The ``Dockerfile`` default moves from 3.14 to
  3.13. See :ref:`upgrading-docker`.

.. _upgrading-0-10:

Upgrading to 0.10
=================

From 0.9. The full list is in the :doc:`0.10.0 </changelogs/0.10.0>` and :doc:`0.10.1 </changelogs/0.10.1>` changelogs.

Configuration
:::::::::::::

- **HTTP caching moved to the** ``http_cache`` **application**, built on hishel 1.x. Move ``http_client.cache.*`` to
  ``http_cache.*``: the :doc:`0.10.0 changelog </changelogs/0.10.0>` shows the old and the new layout side by side.
  ``cacheable_status_codes``, ``cacheable_methods`` and ``allow_stale`` no longer exist, and 0.10 has no way to set
  them (0.11 brings ``http_cache.policy.options`` back). ``allow_heuristics`` moved to
  ``http_cache.storage.arguments.allow_heuristics``, and stays ``false`` by default.
- **Cache entries written by 0.9 are not reused**: hishel 1.x derives another cache key, so the first request for each
  resource goes to the origin. Old rows stay in place, unused.
- **The dashboard** ``enable_ui`` **setting is removed**: use ``dashboard.enabled: false`` to disable the application.
- **The** ``telemetry`` **application is removed**: HARP no longer sends anonymous usage statistics. A leftover
  ``telemetry:`` block is reported as configuration for an unloaded application, and rejected under ``--strict``.
- **A configuration block of an application that is not loaded is reported**, and rejected with the new ``--strict``
  flag.

CLI
:::

- **harp-proxy config is now** ``harp-proxy system config``, with the same options. ``harp-proxy system services``
  is new. Both accept ``--set key=value`` from 0.10.1.

Python API
::::::::::

- The ``harp.typing`` package is renamed ``harp.typedefs``: update your imports.

Storage
:::::::

- **A migration widens** ``blobs.id`` **from 40 to 64 characters**, recorded as revision ``a1c7f3b52e04``. With the
  default ``storage.migrate: true``, starting 0.10 applies it. With ``storage.migrate: false``, run
  ``harp-proxy db:migrate up head`` before starting 0.10 on PostgreSQL or MySQL: until then, a response the cache
  would store fails with a 500. SQLite needs nothing.
- **0.9.1 does not start on the migrated schema** when ``storage.migrate`` is true. The way back is
  ``harp-proxy db:migrate down 29d104241dae`` with 0.10, before reinstalling 0.9.1.

Behaviour changes
:::::::::::::::::

- **The proxy refuses paths it must not forward**: any ``.`` or ``..`` segment (whatever the separator or the
  encoding), control bytes and unparsable paths are answered before anything goes upstream.
- **The shared cache keeps less**: a response marked ``private``, and a response to a request carrying
  ``Authorization``, are no longer served to other callers, and a request sent with ``Cache-Control: no-store``
  bypasses the cache.
- **Credentials are masked** in ``harp-proxy system config`` and in the dashboard API urls.

Docker image
::::::::::::

- Python 3.13, entrypoint and default ``CMD`` as in 0.9. The ``latest`` tag now follows every mainline stable release
  (it was pinned to ``0.9.x``). See :ref:`upgrading-docker`.

.. _upgrading-0-9:

Upgrading to 0.9
================

From 0.8. The full list is in the :doc:`0.9.0 </changelogs/0.9.0>` and :doc:`0.9.1 </changelogs/0.9.1>` changelogs. The
Docker image changed more in this release than anything else: read :ref:`upgrading-docker` before you upgrade it.

Configuration
:::::::::::::

- **Python 3.13 is the minimum**: 3.12 is no longer supported.
- **The event order changed**: transaction markers can now be modified before the storage is scheduled. Handlers that
  relied on the previous order must be checked.
- **Storage markers** give finer control over what is stored: ``skip-request-body-storage``,
  ``skip-response-body-storage``, ``skip-request-headers-storage``, ``skip-response-headers-storage``,
  ``skip-request-storage`` and ``skip-response-storage``.

CLI
:::

- **The script is renamed from** ``harp`` **to** ``harp-proxy``. Update service files, scripts, ``docker run``
  commands and Compose ``command:`` entries.

Storage
:::::::

- **A migration makes the message headers column nullable** (revision ``29d104241dae``), so headers can be left out
  of storage. On PostgreSQL and MySQL, starting 0.9 applies it with the default ``storage.migrate: true``. With
  ``storage.migrate: false``, run ``harp-proxy db:migrate up head`` first.

Docker image
::::::::::::

- Entrypoint, default ``CMD``, default storage url, working directory, configuration path, user and Python version all
  changed. See :ref:`upgrading-docker`.

.. _upgrading-0-8:

Upgrading to 0.8
================

The oldest line this page covers, and the baseline of :ref:`upgrading-docker`. From 0.7. The full list is in the
:doc:`0.8.0 </changelogs/0.8.0>` and :doc:`0.8.1 </changelogs/0.8.1>` changelogs.

Configuration
:::::::::::::

- **The circuit breaker is disabled by default.**
- **The rules application is loaded by default** with ``harp start`` and ``harp server``.
- Endpoints can include a full path (``http://example.com/api/v1/endpoint1/``), and not exposed endpoints can be
  declared.
- Custom controller types with their own settings can be declared as services.

CLI
:::

- ``harp version`` prints the version, and every command accepts ``--set x=y`` or ``--set x y``.

Storage
:::::::

- No schema change. The storage engine is now a service built by dependency injection.

Python API
::::::::::

- The ``EVENT_READY`` and ``EVENT_SHUTDOWN`` events take and provide an ``ASGIApplication`` instead of an
  ``ASGIKernel``, and ``ProxyFilterEvent`` takes an optional ``transaction``.

.. _upgrading-docker:

Docker image since 0.8
======================

The image changed in 0.9, and again in 0.13, 0.14 and 0.15. The values below were read from the published
``makersquad/harp-proxy`` images with ``docker image inspect`` and ``docker run``, and from the ``Dockerfile`` at each
tag. The 0.15 column is the ``Dockerfile`` on ``main``, not an inspected image.

.. list-table::
    :header-rows: 1
    :widths: 16 22 22 20 20

    - - Setting
      - 0.8.1
      - 0.9.0, 0.10.1, 0.11.1
      - 0.14.1
      - 0.15
    - - Entrypoint
      - ``/tini -- /opt/venv/bin/python3 -m harp``
      - ``harp-proxy``
      - ``harp-proxy``
      - ``harp-proxy``
    - - Default ``CMD``
      - ``server``
      - ``--help``
      - ``--help``
      - ``--help``
    - - Init process
      - ``tini``, as PID 1
      - none: use ``docker run --init``
      - none
      - none
    - - Default storage
      - ``DEFAULT__HARP__STORAGE__URL=sqlite+aiosqlite:///data/harp.db``
      - none: in memory
      - none: in memory
      - none: in memory
    - - Working directory
      - ``/opt/harp``
      - ``/app``
      - ``/app``
      - ``/app``
    - - Data directory
      - ``/opt/harp/data``, a link to ``/var/lib/harp/data``
      - none
      - none
      - ``/data``, owned by ``harp``
    - - ``/etc/harp.yaml``
      - shipped (``{}``), linked from ``/opt/harp/harp.yaml``
      - not shipped, still read when present
      - not shipped, still read when present
      - not shipped, still read when present
    - - User
      - ``harp``, uid 500
      - ``harp``, uid 1000
      - ``harp``, uid 1000
      - ``harp``, uid 1000
    - - Python
      - 3.12.10
      - 3.13.9, 3.13.16, 3.13.17
      - 3.14.10
      - 3.14
    - - Exposed ports
      - 4080
      - 4000 to 4999
      - 4000 to 4999
      - 4000 to 4999
    - - Healthcheck
      - none
      - none
      - ``/healthz`` on port 4000
      - ``/healthz`` on port 4080
    - - Package manager
      - ``pip`` present
      - ``pip`` present
      - no ``pip``
      - no ``pip``, ``apt``, ``dpkg`` or ``perl``
    - - Log format
      - default
      - default
      - ``LOGGING_FORMAT=json``
      - ``LOGGING_FORMAT=json``

What to check on a deployment moving from a 0.8 image to 0.9 or later:

- **A command that overrides the entrypoint or the command**: ``/tini -- /opt/venv/bin/python3 -m harp`` no longer
  exists. Use ``harp-proxy``. A deployment relying on the default ``CMD`` (``docker run makersquad/harp-proxy``) now
  prints the help and exits: pass ``server``.
- **Signal handling**: the 0.8 image ran ``tini`` as PID 1. Later images have no init process: add ``docker run
  --init`` (``init: true`` in Compose) if you need orphaned child processes reaped.
- **The SQLite database**: the 0.8 image set ``DEFAULT__HARP__STORAGE__URL`` to a file in ``/opt/harp/data``. Later
  images do not, and without ``storage.url`` HARP stores in memory: the history is lost at every restart, with no
  error. Set ``storage.url`` in your configuration. For SQLite, mount a volume on a directory of your choice (``/data``
  from 0.15) and point the url at it. For production, use PostgreSQL.
- **Mounted paths**: a volume on ``/var/lib/harp/data`` or ``/opt/harp/data`` is no longer used. The files 0.8 wrote
  there belong to uid 500 and the user is uid 1000 from 0.9: change the owner of the directory you keep
  (``chown 1000:1000``), or the database cannot be opened for writing.
- **The configuration file**: HARP still reads ``/etc/harp.yaml`` and ``/etc/harp.yml`` when they exist, so a mount at
  those paths keeps working. The image no longer ships an empty ``/etc/harp.yaml``.
- **The Python version**: 3.12 becomes 3.13 in 0.9, and 3.14 in 0.14. A derived image that copies a virtual
  environment or compiled extensions between Python versions must be rebuilt.
- **Building the image yourself**: the ``Dockerfile`` of 0.9.0 and 0.10.1 defaults to ``PYTHON_VERSION=3.14``, while
  the published images of those tags run 3.13. From 0.11 the default is 3.13. Pass ``--build-arg
  PYTHON_VERSION=3.13`` to build the older tags as published.

Other image changes are described in their release sections: no MySQL driver and no pip in 0.13
(:ref:`upgrading-0-13`), JSON logs in 0.14 (:ref:`upgrading-0-14`). In 0.15 the ``Dockerfile`` also adds the ``/data``
directory, moves the healthcheck to port 4080 (the dashboard port, bound even when no endpoint is configured, see
:doc:`/start/docker`), and strips ``apt``, ``dpkg``, the util-linux tools, ``login`` and ``perl``: a derived image
cannot install packages with ``apt``.

.. _upgrading-replicas:

Upgrading several replicas
==========================

Several HARP replicas share one PostgreSQL database, so they share its schema. During an upgrade, replicas of the old
and the new version can run against it at the same time.

Compatibility policy
::::::::::::::::::::

From 0.15 on, a migration stays compatible with the previous minor version: it expands the schema (new nullable
columns, new tables, new indexes, wider columns), and the previous version keeps working on it. What the new version no
longer uses is removed one release later (contract).

Recreate
::::::::

The simplest path, with a short downtime: stop every replica, then start the new version. On Kubernetes, set the
Deployment strategy:

.. code-block:: yaml

    spec:
      strategy:
        type: Recreate

Kubernetes then terminates every pod of the old version before it creates the new ones.

With ``storage.migrate`` on (the default), each new replica migrates at start. With several replicas, they migrate at
the same time and all but one can fail to start (``Could not run migrations``). The schema still ends at the new
revision and their next start succeeds: on Kubernetes they restart and succeed; outside it, without a restart policy,
they stay down. To avoid it, set ``storage.migrate: false`` and run the migration job of the next section before
starting the new version.

Rolling upgrade
:::::::::::::::

Kubernetes' default strategy, ``RollingUpdate``, starts new pods before the old ones are gone. With the default
``maxSurge`` and ``maxUnavailable`` (25% each, the surge rounded up and the unavailable count rounded down), even a
single replica gets its new pod before the old one stops. The migration then runs once, before the rollout:

1. Set ``storage.migrate: false`` on every replica.
2. Run the migration with the new version, as a job using the new image and the replicas' configuration:

   .. code-block:: shell

       harp-proxy db:migrate up head

3. Roll out the new version.

The old replicas keep serving on the migrated schema, as the policy above guarantees.

Schema newer than the code
::::::::::::::::::::::::::

The schema is checked at start only, never at runtime. A replica refuses to start on a schema newer than its code; one
already running keeps serving. Once the migration ran, an old replica that restarts (crash, eviction, rollback of the
Deployment) does not come back: finish the rollout, or migrate down with the new version first, see :doc:`migrations`.
