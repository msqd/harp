Circuit Breaker
===============

.. versionadded:: 0.7

Interactions with remote resources can fail due to issues like slow network connections, timeouts, or temporary
unavailability. Some faults are short-lived and can be mitigated using retry strategies, but longer
failures need different handling.

To handle long-term remote service failures, your proxies can leverage a
`Circuit Breaker <https://harp-project.net/patterns/circuit-breaker>`_ to lower pressure and responsiveness of API calls
to failing remote services.

Each endpoint has a pool of remote URLs, used in a round-robin manner as long as there are no failures.

.. literalinclude:: ../apps/proxy/examples/pooled.yml
    :language: yaml

When a failure is detected with one of the URLs, the circuit breaker opens (meaning traffic won't go through this URL
anymore), and a fallback pool is eventually used if there aren't enough URLs left.

.. literalinclude:: ../apps/proxy/examples/pooled-fallback.yml
    :language: yaml

If no URLs are available in the active pool, the proxy returns a 503 error code to the client until the circuit breaker
"closes" again for an URL.

After ``check_after`` seconds, whatever made the URL unavailable, the circuit breaker moves it to the half-open state
(``CHECKING``) by itself, and the URL receives live traffic again. Live responses never bring back a URL that is still
down: only ``check_after`` or a probe does.

A response whose status is matched by ``break_on`` counts as a failure as soon as it arrives. Any other response counts
as a success once its body has been read whole; a body that fails midway counts as a failure instead. A response served
from the HTTP cache never reached the upstream, and counts for nothing. Whether those successes and failures close or
reopen the circuit depends on the liveness algorithm:

``naive``
    Counts consecutive successes and failures. ``success_threshold`` successes in a row close the circuit, and
    ``failure_threshold`` failures in a row open it, for another ``check_after`` delay.

``leaky``
    Each failure adds one to a bucket that leaks ``rate`` per second, up to ``capacity``. The circuit opens when the
    bucket reaches ``threshold``, and a success closes it while the bucket is below ``threshold``.

``ignore`` (the default)
    Tracks no score. A single success closes a half-open circuit, and failures never open it.

Each return to ``UP`` or ``CHECKING`` forgets the failures counted so far, so a URL coming back is not tripped again by
its past. A URL whose upstream keeps failing never goes back up.

To reduce the amount of errors passing through, it is possible to setup a probe that will run on a regular basis to
verify the health status of all endpoints. Please note that even URLs that are not in the active pool are probed,
to be able to switch if they are added to the pool.

.. literalinclude:: ../apps/proxy/examples/pooled-healthcheck.yml
    :language: yaml

The circuit breaker conditions for failure are configurable, using a set of named criteria:

.. literalinclude:: ../apps/proxy/examples/pooled-aggressive.yml
    :language: yaml

In this case, the circuit breaker will consider as failed all URLs that either fail on the network level, or send back
a 4xx or 5xx status code. It's generally not a good idea to include 4xx codes here, as it denotes a client error, but if
you do need it and know what you're doing, you can.

The circuit breaker is **disabled** in the default configuration, and should be enabled using a liveness algorithm
selection (good candidates are ``leaky`` or ``naive``).

Configuration
-------------

Configure the circuit breaker for each proxy endpoint under ``proxy.endpoints[].remote``.
The ``liveness`` setting selects the algorithm, ``break_on`` selects which request failures
count against a remote URL, and the optional ``probe`` checks remote health in the background.
``liveness`` can also be set on a single URL under ``remote.endpoints[]``. ``break_on`` accepts
``network_error``, ``unhandled_exception``, ``http_4xx`` and ``http_5xx``, and defaults to
``[network_error, unhandled_exception]``: HTTP error statuses count only once listed.
``check_after`` defaults to ``10.0`` seconds.
See the :doc:`proxy settings reference <../apps/proxy/settings>` for the full configuration.

.. code-block:: yaml

    proxy:
      endpoints:
        - name: example
          port: 4000
          remote:
            endpoints:
              - url: "https://api.example.com/"
            liveness:
              type: naive
              failure_threshold: 3
              success_threshold: 2
            break_on: [network_error, unhandled_exception, http_5xx]
            probe:
              method: GET
              path: /health
              interval: 10.0
              timeout: 5.0

With these thresholds, the naive algorithm marks a URL as down after three consecutive failure
signals, and marks it up again after two consecutive success signals. A success signal resets
the failure count; a failure signal resets the success count. Probes emit success signals for
HTTP 2xx and 3xx responses, and failure signals for other responses or request errors,
independently of ``break_on``.
An absolute probe ``path`` such as ``/health`` replaces the path of the URL: for
``https://api.example.com/v1/``, write ``health`` to probe ``https://api.example.com/v1/health``.

Proxied requests send the same signals, as described above: a network error or unhandled
exception listed in ``break_on``, or a status it matches, is a failure; any other response is a
success once its body has been read. They count towards ``failure_threshold`` and
``success_threshold`` like probe signals, except that a URL marked down ignores proxied
successes: only a probe or ``check_after`` brings it back.

An error raised before a request reaches the HTTP transport, in a rule or in the cache for instance, is never a failure
of the upstream. Neither is a request refused for an invalid header, or one the transport refuses to send
(``LocalProtocolError``, for example an invalid header value set by a rule). With
``transport.type: httpx.AsyncHTTPTransport`` and ``http2: true``, httpx reports with that same error an upstream's
invalid HTTP/2 frames, and an upstream refusing every stream (``SETTINGS_MAX_CONCURRENT_STREAMS`` at 0) after the first
refusal on each connection: they are not counted either. When HARP cannot tell whether a request was sent, the error
counts: this is the case of any error raised inside a custom ``proxy_transport.type``, or while sending through ``http_client.arguments.proxy``.

Liveness algorithms
~~~~~~~~~~~~~~~~~~~

Set ``liveness.type`` to ``naive`` to count consecutive failures and successes:

.. list-table:: Naive options
    :header-rows: 1
    :widths: 25 15 60

    * - Option
      - Default
      - Meaning
    * - ``failure_threshold``
      - ``1``
      - Consecutive failure signals needed to mark a URL as down. Must be greater than zero.
    * - ``success_threshold``
      - ``1``
      - Consecutive success signals needed to mark a URL as up. Must be greater than zero.

Set ``liveness.type`` to ``leaky`` to accumulate failures in a bucket that drains over time.
Each failure adds one to the bucket, up to its capacity. A failure marks the URL as down when
the level reaches the threshold; a success marks it as up when the level is below the threshold.

.. list-table:: Leaky bucket options
    :header-rows: 1
    :widths: 25 15 60

    * - Option
      - Default
      - Meaning
    * - ``rate``
      - ``1.0``
      - Amount drained from the bucket per second.
    * - ``capacity``
      - ``60.0``
      - Maximum bucket level. Keep it at or above ``threshold``, or the URL is never marked down.
    * - ``threshold``
      - ``10.0``
      - Bucket level at which a failure marks the URL as down.
