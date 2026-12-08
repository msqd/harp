UV & UVX (Recommended)
======================

The fastest way to install and run HARP is using `UV <https://docs.astral.sh/uv/>`_, a fast Python package manager.

Install UV
::::::::::

Install UV on your system:

.. code-block:: shell

    # On macOS and Linux
    curl -LsSf https://astral.sh/uv/install.sh | sh

For other installation methods, see the `UV installation guide <https://docs.astral.sh/uv/getting-started/installation/>`_.

Quick Start with UVX
::::::::::::::::::::

The fastest way to try HARP:

.. code-block:: shell

    # Run HARP directly (UV will automatically install Python 3.13 if needed)
    uvx harp-proxy --help

    # Start a server with example configuration
    uvx harp-proxy server --example sqlite --example proxy:httpbin

This will start the proxy with SQLite storage and a httpbin endpoint. The dashboard will be available at http://localhost:4080.

.. note::
   **Python 3.13, 3.14 or 3.15 Required**

   HARP 0.9 to 0.13 require Python 3.13; HARP 0.14 supports Python 3.13, 3.14 and 3.15. If your system's default Python version is outside that range, you can explicitly specify the Python version:

   .. code-block:: shell

       # Explicitly use Python 3.13 (UV will manage the installation)
       uvx -p 3.13 harp-proxy --help
       uvx -p 3.13 harp-proxy server --example sqlite --example proxy:httpbin

   UV will automatically download and manage the correct Python version for you.

   On Linux, Python 3.15 needs glibc 2.39 or later (Ubuntu 24.04, Debian 13) or musl (Alpine): older systems have no ``orjson`` wheel for 3.15
   and UV would build it from source. On those systems, use ``-p 3.13`` or ``-p 3.14``.

To store in PostgreSQL (the production database), add its extra:

.. code-block:: shell

    uvx --from "harp-proxy[postgresql]" harp-proxy server

HARP runs on uvloop, installed with it everywhere but Windows, where it runs on the asyncio event loop with a warning
(see :doc:`/apps/http_client/index`).

To report errors to Sentry, add the ``sentry`` extra (see :doc:`/apps/contrib/sentry/index`):

.. code-block:: shell

    uvx --from "harp-proxy[sentry]" harp-proxy server

Test Your Proxy
:::::::::::::::

Send some requests through your proxy:

.. code-block:: shell

    # Send requests through the proxy
    curl "http://localhost:4000/get"
    curl "http://localhost:4000/json"

    # View results in the dashboard
    open http://localhost:4080

Local Development
:::::::::::::::::

For development work, clone the repository and use UV:

.. code-block:: shell

    # Clone the repository
    git clone https://github.com/msqd/harp.git
    cd harp

    # Install dependencies
    uv sync

    # Run HARP
    uv run harp-proxy server --example sqlite --example proxy:httpbin

Common Commands
:::::::::::::::

.. code-block:: shell

    # One-time execution (no install needed)
    uvx harp-proxy server --help

    # Run from local project
    uv run harp-proxy server
    uv run harp-proxy server

    # Install dependencies
    uv sync

Next Steps
::::::::::

Now that you have HARP running:

1. **Learn the basics:** :doc:`/develop/quick-start`
2. **Configure your proxy:** :doc:`/operate/configure/index`
3. **Explore features:** :doc:`/features/index`
