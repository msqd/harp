Performances
============

Transaction performances are evaluated based on response time (Time to Last Byte or TTLB, or Time to First Byte or TTFB for a streamed response), which is converted into a score from 0 to 100
(higher is better). We call this rating TPDEX (Transaction Performance Index).

This score is then converted into a letter rating for display.

.. versionchanged:: 0.12

    The response time is the whole exchange, from the request reaching HARP to the last byte of the response body
    sent to the client. Response bodies are streamed, so a slow client or a long download counts in the transaction's
    duration and lowers its TPDEX. Before 0.12 it stopped once HARP had read the upstream's body, before sending it.

.. versionchanged:: 0.14

    A streamed response is graded on its time to first byte (TTFB), not on its last byte: a healthy streaming
    endpoint is not slow for streaming. A response is streamed when its ``Content-Type`` is ``text/event-stream``,
    ``application/x-ndjson`` or ``application/stream+json`` (parameters and case are ignored); a missing
    ``Content-Length`` alone does not make it so. Any other response is graded on TTLB, as before. A response with no
    body bytes has its first byte at its end. Every transaction records both times (``ttfb`` and ``elapsed``, in
    milliseconds); transactions stored before 0.14 have no ``ttfb``, and their TPDEX is not recomputed. Event streams
    were graded on their last byte until then: expect their TPDEX, and any dashboard or alert built on it, to improve.

.. figure:: images/tpdex.png
   :align: center
   :alt: Transaction Performance Index

   Response time (TTLB, or TTFB for a streamed response) to Transaction Performance Index (TPDEX)

* **Y Axis**: TPDEX
* **X Axis**: TTLB in milliseconds (TTFB for a streamed response)

Means over a period
:::::::::::::::::::

The overview's mean TPDEX weighs every stored transaction holding a score the same, whichever hour or day it falls in.
With :ref:`sampling <storage-sampling>`, only the stored transactions are weighed: when endpoints are sampled at
different rates, it is not the mean of the traffic.
Transactions without a score (a request still in progress, for example) are left out, and a period without any scored
transaction has no score at all, which is not a score of 0.

Letter Rating
:::::::::::::

+----------------------+-------------------------+---------------------+
| TPDEX threshold      | Response time threshold | Rating              |
+======================+=========================+=====================+
| 98                   | 25ms                    | A++                 |
+----------------------+-------------------------+---------------------+
| 96                   | 50ms                    | A+                  |
+----------------------+-------------------------+---------------------+
| 93                   | 100ms                   | A                   |
+----------------------+-------------------------+---------------------+
| 83                   | 250ms                   | B                   |
+----------------------+-------------------------+---------------------+
| 69                   | 500ms                   | C                   |
+----------------------+-------------------------+---------------------+
| 49                   | 1s                      | D                   |
+----------------------+-------------------------+---------------------+
| 31                   | 2s                      | E                   |
+----------------------+-------------------------+---------------------+
| 17                   | 4s                      | F                   |
+----------------------+-------------------------+---------------------+
| 0                    | ∞                       | G                   |
+----------------------+-+-----------------------+---------------------+
