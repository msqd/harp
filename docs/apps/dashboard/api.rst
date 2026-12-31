Dashboard API
=============

**This API is internal and unstable.** It serves the dashboard's own frontend: routes, parameters and answers may change
in any version. The :doc:`upgrade notes </operate/upgrading>` announce some of the changes that break a client, not
every change: after an upgrade, check your scripts against your own instance.

It is served on the dashboard port (``4080`` by default, see :doc:`index`).

Access
::::::

- **Authentication**: every route of the dashboard port takes HTTP Basic credentials. By default the user is ``admin``,
  with a password generated and logged at each start; ``dashboard.auth`` sets your own users, or ``type: none`` disables
  the login (see :doc:`index`). Without valid credentials the answer is ``401``.
- **Calls that change state** (any method but ``GET``, ``HEAD``, ``OPTIONS``) must send ``Content-Type:
  application/json``, else ``415``. A ``Sec-Fetch-Site`` other than ``same-origin`` or ``none``, or an ``Origin`` whose
  host and port are not those of ``Host``, is ``403``. Both come before ``404`` and ``405``. ``curl`` sends neither
  header.
- **Errors** under ``/api/`` share one body, ``{status, code, message}``: see :ref:`dashboard-api-errors`.
- **Paths**: under ``/api/``, a trailing slash is ignored, ``HEAD`` and ``OPTIONS`` on a route are ``405`` with
  ``Allow``, an unknown path is ``404``. A path outside ``/api/``, ``/metrics`` aside, belongs to the frontend, not to
  this API.

Examples
::::::::

There is no log-in step: each call carries the credentials. The password of ``admin`` (start-up log or your
configuration) is asked for, and stays out of the shell history. The last two steps need a stored transaction. HARP
serves plain HTTP: reach a remote dashboard over HTTPS, through a reverse proxy.

.. code-block:: shell

    {
    HARP=http://localhost:4080
    printf 'Password of admin: '; read -rs PASSWORD; echo
    AUTH="admin:$PASSWORD"

    # show the version and your user
    curl -u "$AUTH" "$HARP/api/system"

    # list transactions with a filter
    curl -u "$AUTH" "$HARP/api/transactions?method=GET&status=2xx"

    # fetch a blob: the request headers of the newest transaction
    BLOB=$(curl -s -u "$AUTH" "$HARP/api/transactions" |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["items"][0]["messages"][0]["headers"])')
    curl -u "$AUTH" "$HARP/api/blobs/$BLOB"

    # set, then remove, its favourite flag
    ID=$(curl -s -u "$AUTH" "$HARP/api/transactions" |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["items"][0]["id"])')
    curl -u "$AUTH" -X PUT -H 'Content-Type: application/json' "$HARP/api/transactions/$ID/flags/favorite"
    curl -u "$AUTH" -X DELETE -H 'Content-Type: application/json' "$HARP/api/transactions/$ID/flags/favorite"
    }

Routes
::::::

Answers are ``200`` and ``application/json`` unless said otherwise. ``?`` marks a key that is left out when it has no
value; "or null" a key that is always there. Unknown query parameters are ignored. Besides the statuses listed here,
any route can answer ``401`` or ``500``, a wrong method ``405``, and a call that changes state ``403`` or ``415``.

System
------

``GET /api/system``
...................

No parameter.

- ``version``, ``revision``: strings.
- ``user``: the login, or null when authentication is disabled.
- ``development_only_settings``: list of ``{name, message}``, settings unfit for production.
- ``update``: ``{enabled, current, latest, latest_patch, checked_at}``; ``enabled`` is a boolean, ``current`` a string,
  the others a string or null. See :doc:`/operate/update-check`.
- ``sentry_dsn``: where the pages :ref:`report their errors <sentry-dashboard>`, without the secret part of the DSN.
  Absent without the Sentry application or a DSN browsers can use.

``GET /api/system/proxy``
.........................

No parameter. ``endpoints`` is a list of ``{settings, remote}``:

- ``settings``: ``name``, ``port`` (or null), ``description`` (or null).
- ``remote``, or null:

  - ``settings``: ``min_pool_size``, ``break_on`` (list of strings), ``check_after`` (number or null).
  - ``current_pool_name``: string. ``current_pool``: list of URLs.
  - ``probe``: null, or ``{settings}`` with ``method``, ``path``, ``headers`` (object), ``interval`` and ``timeout``
    (numbers or null), ``verify`` (boolean).
  - ``endpoints``: list of ``{settings, status, failure_reasons}``. ``settings`` holds ``url``, ``pools`` and
    ``liveness``; ``status`` is ``-1`` (down), ``0`` (checking) or ``1`` (up); ``failure_reasons`` is a list of strings
    or null. ``liveness.type`` is ``ignore``, ``inherit``, ``naive`` (with ``failure_threshold`` and
    ``success_threshold``) or ``leaky`` (with ``rate``, ``capacity`` and ``threshold``).

Masked as in ``GET /api/system/settings``, probe header values included, with the same gaps (:doc:`/user/system`).

``PUT /api/system/proxy``
.........................

Sets the status of one remote URL. JSON body, all three keys required, others ignored:

- ``endpoint``: the endpoint's ``name``.
- ``action``: ``up``, ``down`` or ``checking``.
- ``index``: position of the URL in ``remote.endpoints``, from ``0``.

Answers as ``GET /api/system/proxy``. ``400`` for a body that does not fit, ``404`` for an unknown endpoint or
index, or an endpoint without ``remote``.

``GET /api/system/settings``
............................

No parameter. An object with the settings of each application, plus ``applications``, those loaded. Its keys follow the
:doc:`configuration </operate/configure/index>`. Secrets HARP recognises read ``***`` (:doc:`/user/system`). **A secret
in a free-form string reads in clear**, for instance in a rule's source, a URL path, a query parameter with an unlisted
name, a probe ``path`` or ``http_client.arguments``. Check before sharing.

``GET /api/system/storage``
...........................

No parameter.

- ``settings``: the storage settings that differ from their default, secrets masked (object).
- ``counts``: ``transactions``, ``messages``, ``blobs``, ``blobs.orphans``, each an integer or null. Sampled by the
  janitor, not counted at the call: empty before the first sample.
- ``sampled_at``: the date of each sample, under the same keys.
- ``period``: seconds between two samples, or null without the janitor.

``GET /api/system/dependencies``
................................

No parameter. ``python``: object, installed package name to version.

Overview
--------

Dates are ISO 8601 strings, durations are milliseconds.

``GET /api/overview``
.....................

- ``timeRange``: ``1h``, ``24h`` (default), ``7d``, ``1m`` or ``1y``. Anything else, empty included, is ``400``.
- ``endpoint``: an endpoint name; all of them when absent or empty. An unknown name gives an answer without traffic.

The answer:

- ``transactions``: one entry per hour (``1h``, ``24h``) or day, with ``datetime``; ``count``, ``errors``,
  ``meanDuration``, ``meanTpdex`` (numbers or null); ``cached`` (integer); ``partial`` (boolean), and ``dropped``?
  (object, kind to count) on partial entries. See :doc:`/user/overview`.
- ``errors``: ``{count, rate}``, ``rate`` being the share of transactions that ended ``5xx`` or ``ERR``, from 0 to 1.
- ``count``, ``meanDuration``: numbers, ``0`` without traffic.
- ``meanTpdex``: number, or null without a scored transaction.
- ``timeRange``: the range answered. ``sampling``: ``{rate}``, the storage sampling rate in effect.

``GET /api/overview/summary``
.............................

No parameter: the last 24 hourly entries, all endpoints.

- ``tpdex``: ``{mean, data}``; ``mean`` is an integer or null, ``data`` a list of ``{datetime, value}``, ``value`` an
  integer or null.
- ``transactions``, ``errors``: ``{rate, period, data}``; ``rate`` is a number written as a **string**, per ``period``
  (``sec``, ``min``, ``hour`` or ``day``); ``data`` is a list of ``{datetime, value}``, ``value`` an integer.

Transactions
------------

``GET /api/transactions``
.........................

Newest first, 40 per page. Transactions in progress are not listed.

.. list-table::
    :header-rows: 1
    :widths: 20 80

    * - Parameter
      - Values
    * - ``page``
      - Integer, from ``1``, the default; lower values count as ``1``. ``400`` if not an integer or too large. Past the
        last page, ``items`` is empty.
    * - ``cursor``
      - A transaction id: only ids at or below it, that is this transaction and older ones. It is not looked up: another
        value is compared as text; only a NUL byte is ``400``.
    * - ``endpoint``
      - Endpoint names.
    * - ``method``
      - ``GET``, ``POST``, ``PUT``, ``DELETE``, ``PATCH``.
    * - ``status``
      - ``2xx``, ``3xx``, ``4xx``, ``5xx``, ``ERR``.
    * - ``flag``
      - ``favorite``, ``NULL`` (no flag).
    * - ``tpdexmin``, ``tpdexmax``
      - Finite numbers. Text that is not a number is ignored. ``inf`` and ``-inf`` bound as infinities, what ``nan``
        lists depends on the database, and ``/filters`` gives all three back as null.
    * - ``tag``, ``remote``
      - Repeat to give several. See :doc:`index` for both.
    * - ``search``
      - Text found, whatever the case, in the endpoint name or in a message summary.
    * - ``from``, ``to``
      - ISO 8601, without an offset meaning UTC; ``from`` included, ``to`` excluded. Write the ``+`` of an offset
        ``%2B``. ``400`` if malformed.

``endpoint``, ``method``, ``status`` and ``flag`` can be repeated or comma separated. A value they do not offer is
ignored, so a mistyped filter does not narrow the list. More than 100 values for one of them is ``400``.

The answer is ``{items, pages, total, inProgress, perPage}``: the last four are integers, ``inProgress`` counting the
transactions in progress that match. Each item of ``items`` is a transaction:

- ``id``, ``type``, ``started_at``: strings.
- ``ttfb``: number or null.
- ``endpoint``?, ``finished_at``? (strings), ``elapsed``? (number), ``tpdex``? (integer).
- ``messages``: list of ``{id, transaction_id, kind, summary, created_at, headers?, body?}``; ``id`` is an integer,
  ``headers`` and ``body`` are blob ids. A request's ``summary`` is its request line, as left by the ``on_request``
  rules: the query string is in clear unless a rule redacts the parameter (:doc:`/apps/storage/redaction`).
- ``tags``: object, key to value.
- ``extras``: open object, such as ``method``, ``status_class``, ``remote``, ``cached`` and ``flags`` (your own).
- ``markers``: list of strings, see :doc:`/apps/storage/markers`.

``GET /api/transactions/filters``
.................................

Takes the parameters of the list; ``search``, ``from`` and ``to`` narrow the counts, the filters are only echoed back
(``page``, ``cursor`` and ``remote`` are ignored). ``400`` as the list for ``tag``, ``from``, ``to`` or too many values.

- ``endpoint``, ``method``, ``status``, ``flag``: ``{values, current}``; ``values`` is a list of ``{name, count}``,
  ``current`` the values asked for, or null. ``flag`` also has ``fallbackName``.
- ``tpdex``: ``{values: ["min", "max"], current: {min, max}}``, each a number or null.
- ``tags``: ``{values, current}``, ``current`` being null without ``tag``; see :doc:`index`.

``GET /api/transactions/{id}``
..............................

One transaction, with the fields of a list item. ``404`` if there is none.

``PUT, DELETE /api/transactions/{id}/flags/{flag}``
...................................................

Sets (``PUT``) or removes (``DELETE``) your flag on a transaction, without a body. The only ``flag`` is ``favorite``.
Repeating a call succeeds. Flags are per user; without authentication, everyone shares the ``anonymous`` user's.

Answers ``{"success": true}``. ``400`` for another flag, ``404`` for an unknown transaction.

Blobs
-----

``GET /api/blobs/{id}``
.......................

The captured headers or body named by a message. Not JSON: the recorded content type (``http/headers``: one ``name:
value`` per line), else ``application/octet-stream``. Some contents are reformatted, so bytes may differ. In headers,
``Authorization``, ``Proxy-Authorization``, ``Cookie`` and ``Set-Cookie`` read ``REDACTED`` unless a rule says otherwise
(:doc:`/apps/storage/redaction`). ``404`` for no such blob, deleted ones included. Served as a download, see
:doc:`index`.

Metrics
-------

``GET /metrics``
................

Prometheus metrics, as ``text/plain``; see :doc:`/operate/prometheus`. The dashboard port asks for its credentials, and
the path is exactly ``/metrics``: ``/metrics/`` is a page of the frontend. Every method gets the metrics, ``HEAD`` and
``OPTIONS`` included, after the checks on calls that change state.

With ``dashboard.metrics_port`` set, that port serves it too, without authentication; every other path there is ``404``.
