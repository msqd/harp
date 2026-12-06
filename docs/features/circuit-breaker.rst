Circuit Breaker
===============

.. versionadded:: 0.7

Interactions with remote resources can fail due to issues like slow network connections, timeouts, or temporary
unavailability. Some faults are short-lived and can be mitigated using :doc:`retry strategies <./retry>`, but longer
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

In this case, the circuit breaker wiill consider as failed all URLs that either fail on the network level, or send back
a 4xx or 5xx status code. It's generally not a good idea to include 4xx codes here, as it denotes a client error, but if
you do need it and know what you're doing, you can.

Options
-------

All options below are set under ``proxy.endpoints[].remote`` (``probe`` and ``pools`` live one level down), and
documented in the :doc:`proxy settings reference <../apps/proxy/settings>`.

``min_pool_size`` (default ``1``)
    Minimum number of usable URLs to keep in the pool. A URL is usable when it is ``UP`` or ``CHECKING``. When the
    ``default`` pool has fewer usable URLs than this, the usable URLs of the ``fallback`` pool join it.

``break_on`` (default ``[network_error, unhandled_exception]``)
    What counts as a failure for the circuit breaker. Accepted values are ``network_error`` (the HTTP client could not
    reach the URL: connection errors, timeouts, protocol errors, invalid certificates), ``unhandled_exception`` (any
    other exception while proxying), ``http_5xx`` (a 5xx response) and ``http_4xx`` (a 4xx response). Any other value is
    rejected at startup.

``check_after`` (default ``10.0``)
    Seconds a URL stays ``DOWN`` before it is moved to ``CHECKING`` and receives live traffic again.

``probe``
    Optional health check, see above. It has no effect unless a liveness algorithm other than ``ignore`` is selected.
    ``method`` (default ``GET``) and ``path`` (default ``/``, resolved against each URL) select the request,
    ``headers`` adds request headers, ``interval`` (default ``10.0``) is the delay in seconds between two rounds,
    ``timeout`` (default ``10.0``) the delay in seconds before a probe request fails, and ``verify`` (default ``true``)
    whether TLS certificates are verified. A response with a 2xx or 3xx status is a success, anything else (or an
    error) is a failure. Credentials in a URL are sent to the probe as a Basic ``Authorization`` header, unless
    ``headers`` already sets one.

``endpoints[].pools`` (default ``[default]``)
    Pools a URL belongs to, among ``default`` and ``fallback``.

``liveness``
    Algorithm and thresholds, see above. It can be set on the remote, and overridden on each URL.

The circuit breaker is **disabled** in the default configuration, and should be enabled using a liveness algorithm
selection (good candidates are ``leaky`` or ``naive``).
