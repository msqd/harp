Dashboard
=========

.. tags:: applications

.. versionadded:: 0.5

The ``harp_apps.dashboard`` application implements the administrative api and micro-frontend.

If enabled, a server will be available (by default, on port `4080`) to access the :doc:`HARP Dashboard
</features/dashboard>` and observe whatever goes through the proxy.

It listens on ``dashboard.host``, which defaults to ``[::]`` (every interface) so a published Docker port keeps working.
Set ``host: 127.0.0.1`` to serve it on the loopback interface only. The startup warning about the dashboard login or
about disabled authentication names the address it listens on. ``dashboard.host`` applies to the dashboard port only,
not to ``metrics_port``, which keeps listening on ``[::]``.

.. toctree::
    :hidden:
    :maxdepth: 1

    API reference <api>
    Services <services>
    Settings <settings>
    Internals </reference/apps/harp_apps.dashboard>


Loading
:::::::

The dashboard application is loaded by default. You can :code:`--disable` it if you want.

.. code-block:: shell

    $ harp-proxy server ... --disable dashboard

.. todo::

    Implement CLI to load or not load an application.


Configuration
:::::::::::::

.. note::

    The dashboard is enabled by default and configured with reasonable defaults.

Main
----

Main settings for the dashboard.

.. literalinclude:: ./examples/main.yml
    :language: yaml

Internal implementation: :class:`DashboardSettings <harp_apps.dashboard.settings.DashboardSettings>`

Authentication
--------------

Configuration for dashboard user authentication.

**By default, the dashboard requires a login.** Without ``dashboard.auth``, HARP generates a random password for the
``admin`` user at each start and logs it once:

.. code-block:: text

    Dashboard login (generated for this boot only): username=admin password=<password> ...

The password is new at every start, kept only as a hash in memory, and never shown in the settings, the storage or any
other log line. Every route of the dashboard port is behind it, ``/metrics`` included. In a container, read it with
``docker logs <container>``.

To choose your own users, configure basic authentication: nothing is generated then.

.. literalinclude:: ./examples/auth.yml
    :language: yaml


.. literalinclude:: ./examples/auth.basic.yml
    :language: yaml

Internal implementation: :class:`BasicAuthSettings <harp_apps.dashboard.settings.auth.BasicAuthSettings>`

.. include:: ./_howto_auth_hash.rst

To explicitly serve the dashboard without authentication, set the type to ``none`` (or
``--set dashboard.auth.type=none``).

.. literalinclude:: ./examples/auth.none.yml
    :language: yaml

.. warning::

    An unauthenticated dashboard exposes everything that goes through the proxy to anyone who can reach its port. HARP
    logs a warning at every start. Only use it behind a network boundary you trust.

.. _dashboard-next:

Preview of the next dashboard
-----------------------------

The dashboard is being rebuilt. The new one is served at ``/next/``, on the same port, beside the current one at ``/``,
which does not change. It lists the transactions: text search, filters, pages, favourites, and updates every 10 seconds
which can be paused. A row opens the transaction in the current dashboard.

The list filters on endpoint, method, status, flag, :ref:`tag <dashboard-api-tags>`, TPDEX score and period. Nothing
ticked is no filter. The counts are those of the search and the period, whatever else is ticked. A value which no longer
exists is still applied, and shown to be unticked; a method, status or flag the API does not filter on is marked as
ignored.

The address holds the search, the filters and the page, under the names of the current dashboard: copied, it opens the
same list. For the period it holds:

- ``period=1h``, ``24h``, ``7d`` or ``30d``: the last hours or days before the address is opened, not before it was
  copied;
- ``from`` and ``to``: dates, in UTC. The page shows them in the time zone of the browser. They win over ``period``.

It is behind the same login and sends the same security headers. No setting turns it off: it is there as long as the
dashboard is.

A page which fails is replaced by an error page, to load it again or go back to the home page. With the :doc:`Sentry
application </apps/contrib/sentry/index>` and its DSN, the error is also sent to Sentry: see :ref:`what is sent
<sentry-dashboard>`.

Metrics port
------------

``dashboard.metrics_port`` opens a second port serving only ``/metrics``, **unauthenticated by design**, so Prometheus
can scrape it without credentials. Any other path there answers 404. Keep it on a private network. See
:doc:`/operate/prometheus`.


.. _dashboard-api-errors:

API errors
----------

Every error of the dashboard API, under ``/api/``, is answered as ``application/json`` with the same three fields:

.. code-block:: json

    {"status": 400, "code": "invalid_parameter", "message": "Invalid 'page': expected an integer"}

``code`` is stable and meant for programs, ``message`` is meant for people and may change.

.. list-table::
    :header-rows: 1

    * - ``status``
      - ``code``
      - Cause
    * - ``400``
      - ``invalid_parameter``
      - A query or body value that cannot be used, such as an unknown or empty ``timeRange``.
    * - ``401``
      - ``unauthorized``
      - Missing or wrong credentials. The answer carries ``WWW-Authenticate``, and is this JSON on pages too.
    * - ``403``
      - ``forbidden``
      - A cross-site request that changes state.
    * - ``404``
      - ``not_found``
      - Unknown path or identifier.
    * - ``405``
      - ``method_not_allowed``
      - A method the route does not take, ``OPTIONS`` and ``HEAD`` included. ``Allow`` lists the ones it takes.
    * - ``415``
      - ``unsupported_media_type``
      - A request that changes state without ``Content-Type: application/json``.
    * - ``500``
      - ``internal_error``
      - A failure in HARP. The cause is in its logs, never in the answer.

Authentication is checked first, then ``403`` and ``415``, then the path and method.

The routes, their parameters and their answers are in :doc:`api`.


.. _dashboard-security-headers:

Security headers
----------------

Every dashboard response carries ``X-Content-Type-Options: nosniff`` and ``X-Frame-Options: DENY`` and ``Referrer-Policy: same-origin``; the built
dashboard also sends a ``Content-Security-Policy`` that allows only its own scripts, styles and API, and forbids
framing (``frame-ancestors 'none'``). The dashboard cannot be embedded in another page. With a Sentry DSN, the policy
also lets the pages connect to the origin of that DSN, for their :ref:`error reports <sentry-dashboard>`. The answer to
a request without a valid login (``401``) does not name it.

Requests that change state (every method but ``GET``, ``HEAD`` and ``OPTIONS``) are refused unless they are
``application/json`` and come from the dashboard itself: a cross-site ``Origin`` or ``Sec-Fetch-Site`` is answered
``403``, a missing JSON content type ``415``. Scripts calling these routes must send ``Content-Type: application/json``.

Captured message bodies (``/api/blobs/{id}``) are served with ``Content-Disposition: attachment`` and
``Content-Security-Policy: sandbox; default-src 'none'``: opening one in a browser downloads it, and it never runs as
a page of the dashboard.


Static files and caching
------------------------

The built dashboard is served compressed: the frontend build writes a ``.br`` and a ``.gz`` file next to each text
asset, and the client gets the best one its ``Accept-Encoding`` allows, or the plain file.

- Bundled assets (``/assets/``, their name carries a hash of their content) are kept by the browser for a year
  (``Cache-Control: public, max-age=31536000, immutable``).
- ``index.html`` and every other static file are checked at each use (``Cache-Control: no-cache``): unchanged, they are
  answered ``304 Not Modified``, with no body.
- Captured message bodies (``/api/blobs/{id}``) are kept one hour, by the browser only
  (``Cache-Control: private, max-age=3600``).


.. _dashboard-api-tags:

Filtering transactions by tag
-----------------------------

Transactions carry tags (``key`` to ``value``). ``GET /api/transactions`` filters on them with ``tag=key:value``,
repeated: the pair is split on the first ``:``, so a value may hold colons (``tag=target:http://host:80``) and a comma
belongs to the value. Several values of one key match any of them, different keys must all match, and the filter
combines with the other filters, ``search``, ``from`` and ``to``.

.. code-block:: shell

    $ curl -u admin 'http://localhost:4080/api/transactions/?tag=client:acme&tag=client:globex&tag=env:prod'

A pair no transaction carries lists nothing. A pair without ``:`` or with an empty key, more than 100 pairs, or more than 20 distinct keys is answered
``400``. A key or value holding a NUL byte matches nothing.

``GET /api/transactions/filters`` returns a ``tags`` facet: per key, the 20 most frequent values with their counts, most
frequent first (ties by value), counted over the same ``search``, ``from`` and ``to`` as the other facets, transactions
in progress left out, and not narrowed by the selected filters. ``current`` holds the ``{key: [values]}`` asked for.
Values beyond the top 20 of a key are not listed, but ``tag=key:value`` still filters on them.

.. code-block:: json

    {"tags": {"values": {"client": [{"name": "acme", "count": 12}, {"name": "globex", "count": 3}]},
              "current": {"client": ["acme"]}}}


Filtering transactions by remote
--------------------------------

Each transaction records the base URL of the remote that served it, as ``extras.remote`` in
``GET /api/transactions`` and ``GET /api/transactions/{id}``. It is recorded as soon as the remote is chosen, so
transactions still in progress (and abandoned ones) match the filter too.

Credentials (``user:password@``), query string and fragment are never stored (``https://user:pw@api.example/v1?k=v`` is
recorded ``https://api.example/v1``), but the path is: a secret held in a remote's base path
(``/services/T0/B0/TOKEN``) is stored with each transaction and appears in the info-level proxy log lines. Keep secrets
in credentials or the query string, or in a header.

``extras.remote`` is ``null`` for a transaction recorded before this was kept, and for one that ended before the
remote was recorded: none available, a routing error, a URI too long, or a response set by a request filter (a rule
on the request). A request rejected while its body is read (too large, too slow) is ``null`` only when storage read
the body before a remote was chosen; with ``skip-request-storage``, messages shed under pressure, or a client
disconnecting mid-body, the remote is recorded first and stays. A response-filter rule runs after the remote is
recorded. On a cache hit it is the remote that would have served the request. A remote URL longer than 2048
characters is refused at start.

``GET /api/transactions`` filters on it with ``remote=<url>``, repeated to match any of several. A comma belongs to the
value. The match is exact on the stored value: a bare host is stored with a trailing slash (``https://api.example/``),
the host lowercased, the path as configured. The filter combines with the other filters, ``search``, ``from`` and ``to``.

.. code-block:: shell

    $ curl -u admin 'http://localhost:4080/api/transactions/?remote=https://api.example/v1&method=POST'


Dev Server
----------

Explicit configurations for the dashboard's micro frontend dev server, served by vitejs.

.. literalinclude:: ./examples/devserver.yml
    :language: yaml

.. admonition:: Internal

    You most likely don't need to configure the dev server unless you're working on harp's internals.

Enable/disable
--------------

To disable the dashboard globally, do not load the ``dashboard`` application.

.. code-block:: shell

    $ harp-proxy server ... --disable dashboard
