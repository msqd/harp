HTTP Server
===========

.. tags:: applications

.. versionadded:: 0.15

The ``harp_apps.http_server`` application holds the settings of the server HARP runs on (Hypercorn). It is loaded by
default, like ``http_client`` is for the outbound side. The settings apply to every port the server opens, the
dashboard's included.

.. toctree::
    :hidden:
    :maxdepth: 1

    Settings <settings>
    Internals </reference/apps/harp_apps.http_server>


.. _http-server-limits:

Connection limits
:::::::::::::::::

Each open HTTP/2 stream can queue request data in memory before HARP reads it, so ``http2_max_concurrent_streams`` caps
the streams a client keeps open at once on one connection: 32 by default, where Hypercorn's own default is 100. It is
passed to Hypercorn, which announces it in the ``SETTINGS`` frame: a client honouring it waits for a free stream, one
opening more than announced has its connection closed with a ``GOAWAY`` (``PROTOCOL_ERROR``) and the extra stream is
never served. Budget the memory of an instance with its expected connections times this value, and lower it (down to
``1``) for a small memory limit.

Hypercorn has **no cap on the number of connections** it accepts: HARP cannot offer one, and these settings do not
pretend to. The closest control it has is ``backlog`` (100 by default, Hypercorn's default), the length of the operating
system's queue of connections waiting to be accepted: once full, new connections are refused or delayed by the system,
which is no limit on the connections already accepted. Bound those from outside HARP: the container's or process's open
files limit (``ulimit -n``), or the limits of the load balancer in front of it.

.. code-block:: yaml

    http_server:
      http2_max_concurrent_streams: 32
      backlog: 100

Both can also be set with ``--set http_server.backlog=200`` or ``HARP_HTTP_SERVER__BACKLOG=200``.

If the application is disabled (``--disable http_server``) or absent from the ``applications`` list, the server runs
with the defaults above.

.. note::

    These settings were never released under ``proxy``: the ``proxy.http2_max_concurrent_streams`` and
    ``proxy.backlog`` keys of the 0.15 development builds are gone. Like any unknown ``proxy`` key, they are refused
    when the configuration is loaded (``Extra inputs are not permitted``).
