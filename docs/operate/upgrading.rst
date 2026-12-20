.. _upgrading-0-15:

Upgrading to 0.15
=================

Helm chart
::::::::::

- **The bundled PostgreSQL is the chart's own**: the Bitnami ``postgresql`` subchart is gone (its images are no longer
  published), and ``postgresql.enabled: true`` now deploys the official ``postgres`` image, which HARP uses for its
  storage with no other setting. The Bitnami values (``postgresql.auth.password``, ``postgresql.primary.*``,
  ``postgresql.service.ports.postgresql`` and the rest) are ignored: the values are now ``postgresql.image``,
  ``postgresql.auth`` (``username``, ``database``, ``existingSecret``, ``existingSecretPasswordKey``),
  ``postgresql.persistence``, ``postgresql.resources``, ``postgresql.podSecurityContext`` and
  ``postgresql.securityContext``. See :doc:`/start/helm`.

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

- **Request bodies over 32 MiB are refused**: the chart sets ``proxy.max_request_body_size`` to ``32MiB`` (new value
  ``maxRequestBodySize``), and a larger body is answered ``413`` and never forwarded. The proxy holds a whole body in
  memory, about twice its size, so a body with no cap could OOM-kill the pod under the memory limit. To accept larger
  bodies, raise the cap and the memory limit together, keeping the limit above twice the cap plus about ``200Mi``:
  ``--set maxRequestBodySize=100MiB --set resources.limits.memory=1Gi``. ``--set maxRequestBodySize=null`` removes the
  cap.

- **The default in-memory storage grows under steady traffic** until the pod reaches its memory limit and is
  restarted, losing what it recorded. It is for evaluation: use PostgreSQL for anything else, with
  ``postgresql.enabled`` or an external ``storage.url``. See :doc:`/start/helm`.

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
