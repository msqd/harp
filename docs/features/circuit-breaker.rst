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
(``CHECKING``) by itself. This is an intermediate state where the URL receives live traffic again, and its failure
history is forgotten. Each response that is not a failure (not matched by ``break_on``) counts as a success for the
liveness algorithm. With ``naive`` or ``leaky``, once ``success_threshold`` successes are reached the circuit breaker
closes and the URL is added back to the active pool, while a failure (as soon as ``failure_threshold`` is reached)
reopens it, for another ``check_after`` delay. With the default ``ignore`` liveness, which tracks no score, a single
success closes it. A URL whose upstream keeps failing never goes back up.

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

The circuit breaker is **disabled** in the default configuration, and should be enabled using a liveness algorithm
selection (good candidates are ``leaky`` or ``naive``).
