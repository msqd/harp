Overview
========

The «Overview» navigation item shows agregated metrics about the system.

Top metrics shows a quick summary over the last 24 hours, graphs shows agregated statistics for the the selected time
range.

.. figure:: images/overview.png
    :class: screenshot


* **Performances**: Average hourly performances of HTTP transactions, over the last 24 hours.
* **Transactions**: Average hourly transaction count, over the last 24 hours.
* **Errors**: Average hourly error count, over the last 24 hours.
* **Transactions Overview**: Detailed transaction count and errors over the selected time range. If you have more than
  one endpoint, one graph per endpoint will be available too.


.. _dashboard-overview-sampling:

Sampling
::::::::

When storage sampling is set (see :ref:`storage-sampling`), only a share of the transactions is stored. ``GET
/api/overview`` returns ``sampling``, with the ``rate`` in effect, and the counts are the stored transactions, not
extrapolated::

    {"count": 120, ..., "sampling": {"rate": 0.1}}

The rate is the current setting, applied to every bucket of the range, including past ones stored under an earlier rate.
Without ``endpoint=`` it is the global rate, whatever the per-endpoint overrides; with ``endpoint=`` it is that
endpoint's rate.


.. _dashboard-overview-partial:

Partial time buckets
::::::::::::::::::::

When the storage sheds load (see :ref:`storage-load-shedding`), the transactions of the time buckets concerned are only
a part of the traffic. Each bucket of the ``transactions`` list of ``GET /api/overview`` carries a ``partial`` flag,
``false`` when nothing was dropped. A partial bucket also carries ``dropped``, the number of items dropped in it, per
kind (``transactions``, ``messages``, ``bodies``)::

    {"datetime": "2026-12-06T12:00:00Z", "count": 41, ..., "partial": true, "dropped": {"bodies": 3, "transactions": 1}}

The drop counts are global: they flag the bucket whatever the ``endpoint`` filter. The flag is read from the stored drop
counts, so it survives a restart of HARP. After a crash, the drops since the last completed write are missing: up to a minute of them, plus the time the queue takes to drain under pressure.
