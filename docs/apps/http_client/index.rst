HTTP Client
===========

.. tags:: applications

.. versionadded:: 0.5

.. versionchanged:: 0.10

    Caching functionality was extracted to the separate :doc:`http_cache </apps/http_cache/index>` application.

The ``harp_apps.http_client`` application implements the core HTTP client features for making HTTP requests to
external services.

The application defines a coherent set of :doc:`services <services>` that are used to interact with external HTTP
services, allowing other mechanisms to hook into the request/response lifecycle (cache, rules, ...).

For HTTP caching functionality, see the :doc:`http_cache </apps/http_cache/index>` application, which provides
RFC 9111-compliant caching using `Hishel 1.0 <https://hishel.com/>`_.

.. toctree::
    :hidden:
    :maxdepth: 1

    Events <events>
    Services <services>
    Settings <settings>
    Internals </reference/apps/harp_apps.http_client>


Overview
::::::::

The HTTP client provides efficient and configurable HTTP request handling for making requests to external
services. It is designed to be integrated seamlessly into the ``harp`` framework and supports extensibility
through transport wrappers.

Features
::::::::

- **Async HTTP Client:** Built on `httpx <https://www.python-httpx.org/>`_ for high-performance async requests
- **Configurable Timeouts:** Allows setting custom timeout values for requests
- **Transport Layer:** Flexible transport architecture supporting middleware and extensions
- **Event System:** Hooks for request/response lifecycle events
- **Extensible:** Supports integration with caching, rules, and other applications

Loading
:::::::

The HTTP client application is loaded by default when using the `harp-proxy server` command.

Configuration
:::::::::::::

Below is an example configuration for the HTTP client:

.. literalinclude:: ./examples/simple.yml
    :language: yaml

Configuration options:

- **timeout:** Specifies the request timeout duration in seconds (default: ``30.0``)
- **transport:** The base HTTP transport implementation (default: ``harp_apps.http_client.aiohttp_transport.AiohttpTransport``)
- **proxy_transport:** The proxy transport wrapper (default: ``AsyncFilterableTransport``)

Alternative transports
::::::::::::::::::::::

``transport.type`` takes the full class path of any httpx ``AsyncBaseTransport``. The default is
``harp_apps.http_client.aiohttp_transport.AiohttpTransport``, which sends requests with aiohttp instead of httpcore, and
the server runs on uvloop where it is available. To get httpx's own transport back (HTTP/2 upstream, retries, a CA path
as ``verify``, ``max_keepalive_connections``, client certificates, proxies):

.. code-block:: yaml

    http_client:
      transport:
        type: httpx.AsyncHTTPTransport

A transport must keep headers as given (order, duplicates, casing), add none, hand the body over undecoded, follow no
redirects, and raise the httpx exceptions for timeouts and network errors: the proxy classifies failures from those.
The common arguments are ``verify``, ``retries`` and ``limits`` (``httpx.Limits``); the timeout comes from the client. A
transport honours them or refuses them at startup. The aiohttp one refuses ``retries`` above 0,
``limits.max_keepalive_connections``, a ``verify`` that is neither a boolean nor an ``ssl.SSLContext`` (a CA path),
``http2``, ``http1: false``, ``cert``, ``proxy``, ``uds``, ``local_address``, ``socket_options`` and ``trust_env``, with
a message naming ``httpx.AsyncHTTPTransport``. ``verify: true`` trusts what httpx trusts: ``SSL_CERT_FILE``, else ``SSL_CERT_DIR``, else
certifi. The ``write`` timeout is not applied, an ``Expect`` header is left out, the upstream connection is HTTP/1.1 only (responses always report
HTTP/1.1), and response parsing is stricter than httpx's: a response with both ``Content-Length`` and
``Transfer-Encoding``, or a 204 with a body, answers 502. The ``read`` timeout bounds each wait: for the
upstream to take more of the request, for the response head, for a chunk of the response body. An interim response (1xx)
restarts the wait for the head. A response head is refused (502) past 16 KiB for one line and 256 headers.

With the aiohttp transport on Linux, the ``read`` timeout starts again each time the upstream's system acknowledges some
of the request body. These steps grow with the receive buffer of the upstream (by default, up to 6 MB on many Linux
systems). Once its system holds the whole body, the upstream has one timeout to read the rest and answer. An upstream
that reads, in each timeout, less than its receive buffer holds can therefore be cut: raise ``http_client.timeout`` for it.
An upstream that stops reading part-way is cut after one to two timeouts. An upstream read slowly but not cut keeps its
connection, one of ``limits.max_connections``, for the whole upload. On other systems, HARP only knows that its own
socket has room again, which can take megabytes: raise the timeout for slow upstreams there.

An upstream connection with some of the request left to send when the response ends (the upstream answered before it read
the body) is closed, not reused.

The startup log names the upstream transport and the event loop in use.

For caching configuration, see the :doc:`http_cache </apps/http_cache/index>` application documentation.

Internal Implementation
:::::::::::::::::::::::

The internal implementation leverages the following classes:

- :class:`HttpClientSettings <harp_apps.http_client.settings.HttpClientSettings>` - Client configuration
- :class:`AsyncFilterableTransport <harp_apps.http_client.transports.AsyncFilterableTransport>` - Transport wrapper

For cache implementation details, see the :doc:`http_cache </apps/http_cache/index>` application.

Full example
::::::::::::

.. literalinclude:: ./examples/full.yml
    :language: yaml
