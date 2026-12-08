Python & PIP
============

Harp is also installable using a Python package manager (most likely, `pip`).

Install with PIP
::::::::::::::::::

You need a working Python 3.13, 3.14 or 3.15 environment with the `pip` package manager (or another package manager of your choice).

.. note::
   On Linux, Python 3.15 needs glibc 2.39 or later (Ubuntu 24.04, Debian 13) or musl (Alpine): older systems have no ``orjson`` wheel for 3.15
   and ``pip`` would build it from source. On those systems, use Python 3.13 or 3.14.

To install it, run:

.. code-block:: shell

    pip install harp-proxy

SQLite storage works out of the box. To store in PostgreSQL (the production database), install its extra:

.. code-block:: shell

    pip install harp-proxy[postgresql]

HARP runs on uvloop, installed with it everywhere but Windows, where it runs on the asyncio event loop with a warning
(see :doc:`/apps/http_client/index`).

To report errors to Sentry, install the ``sentry`` extra (see :doc:`/apps/contrib/sentry/index`):

.. code-block:: shell

    pip install harp-proxy[sentry]


Start a proxy
:::::::::::::

Then, you'll be able to start the server using:

.. code-block:: bash

    harp-proxy server

This will start the proxy using the default settings (in memory sqlite storage) and by default, the dashboard will be
available at http://localhost:4080.

Without configured endpoints, no traffic can be proxied yet. Stop this process and start a server with an endpoint:

.. code-block:: shell

    harp-proxy server --endpoint httpbin=4000:http://httpbin.org

This will start a new harp server with an additional port that will proxy requests to `httpbin.org <http://httpbin.org>`_.

.. include:: _test_your_proxy.rst

.. include:: _next_steps.rst
