Prometheus
==========

.. versionadded:: 0.8

The prometheus integration exposes HARP's internal metrics in a format that prometheus can scrape. This format is
simple, text-based and human readable so it may even be useful outside of prometheus. The integration is provided by
the ``harp_apps.metrics`` application and is not enabled by default (as of version 0.8).


Setup
:::::

To enable it, use ``--enable metrics`` in the command line:

.. code:: bash

    harp-proxy server --enable metrics ...

The ``metrics`` application collects the metrics below. They are served by the dashboard, under ``/metrics`` (see
:ref:`below <prometheus-endpoint>`), never on the proxy ports: a ``/.prometheus/metrics`` request on a proxy port is
proxied to the upstream like any other path.


.. _storage-load-shedding:

Storage load shedding
:::::::::::::::::::::

When the storage queue backs up, HARP sheds observability instead of failing requests: bodies, then messages, then
whole transactions are not stored. A level engages only once the backlog has stayed at or above it for 2 seconds (see
:ref:`storage-recording-capacity`). Shedding is never silent:

* A warning is logged at most every 10 seconds, with the counts dropped since the previous warning. Drops that
  came after the last warning are reported once 10 seconds have passed since that warning (checked
  after every job, so a busy proxy reports it too), when the worker has been idle for 10 seconds, or when the
  application shuts down.
* ``harp_dropped_total{kind="transactions|messages|bodies"}`` counts the same items.
* ``harp_storage_unsampled_total`` counts the transactions left out of storage by ``storage.sampling``.
* ``harp_async_worker_queue_backlog`` reports the queue depth, 0 when the queue is empty.
* The drop counts are also kept in the storage, as the ``storage.dropped.transactions``, ``storage.dropped.messages``
  and ``storage.dropped.bodies`` values of the ``metric_values`` table, so they survive a restart. They are written at
  most once a minute (and at shutdown), only when non-zero. The shutdown tries once: counts it cannot write because
  the database is unreachable are lost. ``GET /api/overview`` uses them to flag the incomplete time
  buckets: see :ref:`dashboard-overview-partial`.

These two metrics are always available on ``/metrics``, whether or not the ``metrics`` application is enabled.


.. _prometheus-endpoint:

Metrics endpoint
::::::::::::::::

``/metrics`` is served on the dashboard port (4080 by default) and follows the dashboard authentication. To also
serve it on a dedicated port, without authentication (off by default), set ``dashboard.metrics_port``:

.. code-block:: yaml

    dashboard:
      metrics_port: 9100

.. warning::

    The dedicated port has **no authentication**: anyone who can reach it reads your metrics. It binds all
    interfaces (``[::]``, like every HARP port) and its address is not configurable: ``dashboard.host`` does not apply to
    it. Restrict it outside HARP:
    a firewall or security group, a Kubernetes ``NetworkPolicy``, or, with Docker, publish it on loopback only
    (``-p 127.0.0.1:9100:9100``). Leave it unset to keep ``/metrics`` behind the dashboard authentication.


Metrics
:::::::

Metrics at the controller level (the middle layer, after the asgi kernel but before most of HARP's overhead). Labels:
``name`` (route name), ``port`` and ``method``, plus the ones listed. The ``method`` label is one of the standard HTTP
methods (``GET``, ``HEAD``, ``POST``, ``PUT``, ``DELETE``, ``CONNECT``, ``OPTIONS``, ``TRACE``, ``PATCH``), or ``other``
for any other method. The remote metrics below follow the same rule.

* ``harp_controller_requests_total``, a requests counter from the controller point of view.
  Labels: ``name``, ``port``, ``method``.
* ``harp_controller_requests_time``, an histogram of requests processing time.
  Labels: ``name``, ``port``, ``method``.
* ``harp_controller_requests_in_progress``, a gauge of requests currently being processed by a controller.
  Labels: ``name``, ``port``, ``method``.
* ``harp_controller_responses_total``, a controller responses counter.
  Labels: ``name``, ``port``, ``method``, ``status``.
* ``harp_controller_exceptions_total``, a controller exceptions counter.
  Labels: ``name``, ``port``, ``method``, ``exception`` (the exception type).

Metrics at the http client level (the innermost layer, when the proxy controller delegates to the http client).
``name`` is the endpoint name.

* ``harp_remote_requests_total``, a requests counter from the http client point of view.
  Labels: ``name``, ``method``.
* ``harp_remote_requests_time``, an histogram of requests processing time.
  Labels: ``name``, ``method``.
* ``harp_remote_requests_in_progress``, a gauge of requests currently being processed by the http client.
  Labels: ``name``, ``method``.
* ``harp_remote_responses_total``, an http client responses counter.
  Labels: ``name``, ``method``, ``status``.
* ``harp_remote_exceptions_total``, an http client exceptions counter.
  Labels: ``name``, ``method``, ``exception`` (the exception type).

Metrics about the state of the endpoints. ``endpoint`` is the endpoint name and ``url`` one of the urls of its remote,
both from the configuration: an endpoint or url that is not configured has no series. A ``url`` label is the
configured url reduced to scheme, host, port and path: the ``user:password@`` part, the query and the fragment are
dropped, so a label never carries credentials. The path is kept as written, so do not put tokens in it. The ``;params``
of the last path segment are dropped too. Urls of one remote that give the same label (same host, different
credentials, query or params) are told apart by a ``(n)`` suffix, ``n`` being their position among them in the
configuration. A warning is logged when the endpoint is set up. Adding, removing or reordering such urls renames or
renumbers their series, so dashboards and alerts that use them may break after a configuration edit.
Like ``harp_dropped_total``, these metrics and the http cache ones below are collected and exposed on ``/metrics``
whether or not the ``metrics`` application is enabled.

* ``harp_proxy_endpoint_up``, a gauge that is ``1`` when the url is ``UP``, ``0`` when it is ``DOWN`` or ``CHECKING``.
  It follows every change of state: liveness, probe, dashboard or the end of ``check_after``. An endpoint that is idle
  or only answered from the cache stays ``CHECKING``, so ``up == 0`` does not mean it is failing: alert on
  ``harp_proxy_pool_size == 0`` or on transitions to ``DOWN`` instead.
  Labels: ``endpoint``, ``url``.
* ``harp_proxy_pool_size``, a gauge of the urls of a pool that are available (not ``DOWN``).
  Labels: ``endpoint``, ``pool`` (``default`` or ``fallback``).
* ``harp_proxy_endpoint_state_changes_total``, a counter of the state transitions of a url, counted as seen at each
  refresh of the pool: a state that came and went between two refreshes is not counted.
  Labels: ``endpoint``, ``url``, ``from`` and ``to`` (each one of ``UP``, ``DOWN``, ``CHECKING``).

Metrics about the http cache, for the ``GET`` and ``HEAD`` requests that look into it (a request that forbids storage
with ``Cache-Control: no-store`` does not).

* ``harp_http_cache_lookups_total``, a counter of lookups. Label: ``result``, one of ``hit`` (answered from the cache),
  ``stale`` (a stored response had expired, was revalidated with the upstream and confirmed by a ``304``) or ``miss`` (anything else, including an expired response refreshed with a ``200``).
* ``harp_http_cache_store_errors_total``, a counter of cache writes that failed. The response is served anyway.

Every label has a bounded set of values: request paths and request URLs are never used as labels. The only urls used
are the configured endpoint urls above, without credentials, query or fragment.

Additionally, a few python-related metrics and info are available, check the metrics endpoint.


Lifecycle state
:::::::::::::::

``harp_state`` is an enum with the states ``setup``, ``up``, ``teardown`` and ``down``, set by the server process
(``setup`` until the ports are bound, ``up`` once they are, ``teardown`` when a shutdown starts, ``down`` at exit).
``/metrics`` is served by the process itself, so a scrape only ever observes ``harp_state{harp_state="up"}``: before
the ports are bound nothing listens, at shutdown connections are closed, and a process that is gone leaves no series.
The other states are for readers inside the process. To know that HARP is not serving, alert on the absence of
``harp_state{harp_state="up"}``: the series goes stale when the target is down. ``absent()`` cannot name an instance, or
see one instance down while another is up, so the rules use two: ``HarpInstanceNotServing`` fires for each target that
is still discovered, fails its scrape (``up == 0``) and served ``harp_state="up"`` in the last hour, and
``HarpNotServing`` for a whole fleet gone. An instance replaced by a new one (rolling update, new instance label) leaves
the service discovery and stays silent.


Alert rules
:::::::::::

``misc/prometheus/alerts.yml`` (in the source repository) holds ready-made alert rules: HARP not serving, an endpoint
with no url available in its default pool, an endpoint going ``DOWN`` repeatedly (first ``DOWN`` included), storage
shedding, a high storage backlog and a high ratio of ``5xx`` responses as clients saw them (a connection error to the
upstream is a ``503``), per endpoint: the ``dashboard`` and ``metrics`` controllers are not counted.

``HarpEndpointFlapping`` counts the ``DOWN`` transitions of a url over 10 minutes, the first one included. A series
that Prometheus has no sample of from 10 minutes earlier (fresh Prometheus, new target, scrape gap) counts only if HARP
created it in the last 10 minutes (``harp_proxy_endpoint_state_changes_created``: without it, the first ``DOWN`` of a
new url are not counted), so a lifetime counter does not fire. A HARP restart resets the counters and hides
flapping until the 10 minutes have passed.

Add it to ``rule_files`` and adjust the thresholds to your traffic:

.. code-block:: yaml

    rule_files:
      - /etc/prometheus/harp-alerts.yml

The endpoint alert reads ``harp_proxy_pool_size == 0`` rather than ``harp_proxy_endpoint_up == 0``, see above. Routing
the alerts is up to your Alertmanager. Check the file with ``promtool check rules``;
``misc/prometheus/alerts.test.yml`` holds its unit tests (``promtool test rules``).


Scrape configuration
:::::::::::::::::::::

Here is an example scrape configuration for prometheus, against the dashboard port. It follows the dashboard
authentication: add ``basic_auth`` credentials, or scrape ``dashboard.metrics_port`` instead.

.. code-block:: yaml

    scrape_configs:
      - job_name: harp
        honor_timestamps: true
        scrape_interval: 10s
        scrape_timeout: 10s
        metrics_path: /metrics
        scheme: http
        static_configs:
          - targets:
              - url.or.ip.for.harp.example.com:4080


Demo with Grafana
:::::::::::::::::

The kitchen-sink demo (``misc/kitchen-sink`` in the source repository) runs Prometheus, with the alert rules above, and
Grafana with a provisioned dashboard: request rate, latency (p50, p95, p99), error rate, upstream requests and the urls
available in each pool, per endpoint. See its ``README.md``. ``misc/kitchen-sink/grafana/dashboards/harp.json`` can be
imported in your own Grafana: pick your Prometheus datasource, its uid is ``prometheus`` in the demo.


.. seealso::

    - :doc:`Applications Reference » Metrics </apps/metrics/index>`



Scratchpad
::::::::::

**How many requests per second are being processed through harp server?**

.. code:: promql

    # everything that goes into a controller, averaged by 1 minute periods
    sum(rate(harp_controller_requests_time_count[1m]))

.. code:: promql

    # everything that goes into the http client, including cached requests that does not
    # trigger an external request, averaged over 1 minute.
    sum(rate(harp_remote_requests_time_count[1m]))

**Kernel overhead computation**
