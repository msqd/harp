Transaction Markers
===================

.. versionadded:: 0.9

The storage application recognizes specific transaction markers that control how transaction data is persisted.
Markers can be added to transactions through the :doc:`rules application </apps/rules/index>` or programmatically
through the transaction API.

Vocabulary
::::::::::

One prefix per cause:

================  ==============================================  ==========================================================
Prefix            Cause                                           Markers
================  ==============================================  ==========================================================
``skip-``         A rule asked for it                             ``skip-storage``, ``skip-request-storage``,
                                                                  ``skip-response-storage``, ``skip-request-body-storage``,
                                                                  ``skip-response-body-storage``,
                                                                  ``skip-request-headers-storage``,
                                                                  ``skip-response-headers-storage``
``shed-``         Storage dropped data under pressure             ``shed-messages``, ``shed-bodies``
``truncated-``    A recording cap cut the data                    ``truncated-request-body``, ``truncated-response-body``
``client-``       The client went away                            ``client-disconnected``
``upstream-``     The upstream went away                          ``upstream-disconnected``
``over-budget-``  The request body memory budget was full         ``over-budget-request-body``
``no-store-``     A ``Cache-Control: no-store`` suppressed it     ``no-store-request``, ``no-store-response``
(none)            The transaction never finished                  ``abandoned``
================  ==============================================  ==========================================================

The storage worker sets the ``shed-`` markers when it drops the messages or bodies of a transaction because
of its :attr:`pressure <harp_apps.storage.worker.StorageAsyncWorkerQueue.pressure>`. They tell an empty payload caused
by load shedding apart from one caused by a rule.

.. versionchanged:: 0.12
   Markers are persisted with the transaction (``markers`` column, comma separated) and returned by the transaction API.

Available Markers
:::::::::::::::::

Body Storage Markers
--------------------

``skip-request-body-storage``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When this marker is present on a transaction, the storage worker will **not** persist the request body to blob storage.
The request headers and message metadata (summary, timestamps, etc.) will still be stored normally.

This is useful for:

- Large file uploads that you don't need to retain
- Requests containing sensitive data that should not be persisted
- Compliance requirements that prohibit storing certain request payloads

``skip-response-body-storage``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When this marker is present on a transaction, the storage worker will **not** persist the response body to blob storage.
The response headers and message metadata (summary, timestamps, etc.) will still be stored normally.

This is useful for:

- Large file downloads that you don't need to retain
- Responses containing sensitive data that should not be persisted
- Compliance requirements that prohibit storing certain response payloads

Header Storage Markers
----------------------

.. note::

    These markers are not the way to keep credentials out of storage. They drop every header to hide one, they leave
    the query string in the request summary, and the :doc:`cache </apps/http_cache/index>` does not honour them (only
    ``skip-request-storage`` and ``skip-response-storage`` keep a response out of the cache).
    Credentials are handled by :doc:`redaction <redaction>`.

``skip-request-headers-storage``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When this marker is present on a transaction, the storage worker will **not** persist the request headers to blob storage.
The request body and message metadata (summary, timestamps, etc.) will still be stored normally.

This is useful for:

- Dropping every request header, when :doc:`redaction <redaction>` of the few credential headers is not enough
- Compliance requirements that prohibit storing certain request headers

``skip-response-headers-storage``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When this marker is present on a transaction, the storage worker will **not** persist the response headers to blob storage.
The response body and message metadata (summary, timestamps, etc.) will still be stored normally.

This is useful for:

- Dropping every response header, when :doc:`redaction <redaction>` of the few credential headers is not enough
- Compliance requirements that prohibit storing certain response headers

Truncation Markers
------------------

``truncated-request-body``
~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.12

Set by the storage worker when a request body is longer than the recording cap (``proxy.max_recorded_body_size``,
1 MiB by default). The stored body holds the first bytes of the request, up to the cap; the upstream received it
whole.

``truncated-response-body``
~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.12

Set by the proxy when a response body is longer than the recording cap (``proxy.max_recorded_body_size``, 1 MiB by
default). The stored body holds the first bytes of the response, up to the cap; the client received it whole. The
dashboard shows the truncation on the response. See :ref:`proxy-buffering-and-streaming`.

Client Markers
--------------

``client-disconnected``
~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.12

Set by the proxy when the client goes away before the end of the response body. The transaction is still recorded,
with the response body read until then, and ends when the client left. The dashboard shows it on the response. See
:ref:`proxy-buffering-and-streaming`.

It is also set when the client goes away before the end of its request body: nothing is sent upstream, since the
request is incomplete, and the transaction is recorded as a ``400`` error.

Upstream Markers
----------------

``upstream-disconnected``
~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.14

Set by the proxy when the upstream breaks the connection after its response started, before the end of the body. A read timeout mid-body (the upstream stalled and HARP gave up) sets it too. The
client got the status and the headers, then a body cut short, so the transaction keeps exactly that: the status, the
response headers and the body received (up to the recording cap), not an error response. It is graded by TPDEX like a
completed transaction. The failure counts for the endpoint's liveness as a ``network_error`` under ``break_on``, and
is logged as one warning line.  The marker is returned by the transaction API.

Budget Markers
--------------

``over-budget-request-body``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.15

Set by the proxy when a request body crossed ``proxy.request_body_budget``, or its client's
``proxy.request_body_budget_client_share``, while it was read: the request bodies held in memory by the requests in
flight left no room for it. The client got ``503`` with ``Retry-After``, nothing was sent
upstream, and the transaction is recorded as an error. A request refused on its declared ``Content-Length`` alone is
not recorded. See :ref:`request body budget <proxy-request-body-budget>`.

Abandoned Marker
----------------

``abandoned``
~~~~~~~~~~~~~

.. versionadded:: 0.14

Added by the transaction API, never stored, to a transaction that has no end and started at least 5 minutes ago, in
the list and in the detail. Causes:

- the process that served it crashed;
- storage dropped its end under load;
- a long-lived response (server-sent events, long polling) has been open for more than 5 minutes: it is listed
  ``abandoned`` while still running.

A younger unfinished transaction is in progress: ``GET /api/transactions`` leaves it out of ``items`` and ``total`` and
returns the count of those as ``inProgress``, under the same filters, search and period, on every page. The filter
counts leave them out too. The abandoned transaction is listed with its partial data and is not counted in
``inProgress``, so a crashed row never counts as in progress forever.

No-store Markers
----------------

``no-store-request``
~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.13

Set by the storage worker when the request carries ``Cache-Control: no-store``. Neither the headers nor the body of
the request, nor of its response, are stored: it sets ``no-store-response`` too. The transaction and both message
rows are still recorded, with their summaries.

``no-store-response``
~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 0.13

Set by the storage worker when the response carries ``Cache-Control: no-store``, or when the request did. The headers
and the body of the response are not stored; the request is recorded normally when only the response asked.

These markers tell a payload suppressed on purpose from one shed under load (``shed-``). HARP does not currently
provide a way to override them. See :ref:`what-harp-retains`.

Message Storage Markers
-----------------------

``skip-request-storage``
~~~~~~~~~~~~~~~~~~~~~~~~~

When this marker is present on a transaction, the storage worker will **not** persist the entire request message
(including headers, body, and message metadata).

This is useful for:

- Completely omitting request storage for specific endpoints
- Privacy requirements that prohibit storing any request data

.. versionchanged:: 0.13
   A transaction carrying this marker is not cached either: its response is never stored by the
   :doc:`HTTP cache </apps/http_cache/index>`.

``skip-response-storage``
~~~~~~~~~~~~~~~~~~~~~~~~~~

When this marker is present on a transaction, the storage worker will **not** persist the entire response message
(including headers, body, and message metadata).

This is useful for:

- Completely omitting response storage for specific endpoints
- Privacy requirements that prohibit storing any response data

.. versionchanged:: 0.13
   A transaction carrying this marker is not cached either: its response is never stored by the
   :doc:`HTTP cache </apps/http_cache/index>`.

Transaction Storage Marker
---------------------------

``skip-storage``
~~~~~~~~~~~~~~~~

When this marker is present, the entire transaction (including all messages, headers, and bodies) will **not** be
persisted to storage.

This marker can be set manually in your rules to completely skip storage for specific transactions. It is also
automatically set by the storage worker when it detects high system pressure
(see :attr:`pressure <harp_apps.storage.worker.StorageAsyncWorkerQueue.pressure>` property).

Notes
:::::

- Markers are persisted with the transaction row, written when the transaction ends, even when data is skipped. A
  transaction marked ``skip-storage`` has no row, so its markers are not persisted
- Multiple markers can be combined on a single transaction
- Message-level markers (``skip-request-storage``, ``skip-response-storage``) take precedence over component markers
  (``skip-request-body-storage``, ``skip-request-headers-storage``, etc.)
- The ``skip-storage`` marker takes precedence over all other markers

See Also
::::::::

- :doc:`Rules application </apps/rules/index>` - for examples of how to set markers using rules
