Sentry
======

.. tags:: applications

When a ``dsn`` is configured, the ``harp_apps.contrib.sentry`` application reports to `Sentry <https://sentry.io>`_
the requests HARP fails to proxy and the errors it logs. It also traces requests if you ask for it.

Install the ``sentry`` extra, the Docker images already include it:

.. code-block:: shell

    pip install harp-proxy[sentry]

.. toctree::
    :hidden:
    :maxdepth: 1

    Internals </reference/apps/harp_apps.contrib.sentry>


Configuration
:::::::::::::

The application is not enabled by default. Add the ``sentry`` key to your configuration:

.. literalinclude:: ../../../../harp/config/examples/sentry.yml
    :language: yaml

and enable the application with ``--enable``, by its full name:

.. code-block:: shell

    harp-proxy server --file harp.yml --enable harp_apps.contrib.sentry

``--enable`` adds Sentry to the applications HARP runs. An ``applications:`` list in a configuration file would
replace them: each one you left out of it would not start.

The DSN can also come from the environment, as ``HARP_SENTRY__DSN``. Without a DSN, or with an empty one, the SDK is
not even loaded. HARP refuses to start on a DSN that is not one, or without the ``sentry`` extra.

HARP warns that the ``sentry`` application is not loaded, although its settings are applied, and ``--strict`` stops
the start: see `#2055 <https://github.com/msqd/harp/issues/2055>`_.


.. _sentry-tracing:

Tracing
:::::::

Tracing is off by default: no request is traced, not even one whose caller already sampled it, and HARP adds no
Sentry header to the requests it sends upstream. Set the share of requests to trace, from ``0`` to ``1``:

.. code-block:: yaml

    sentry:
      traces_sample_rate: 0.1

With any value, ``0`` included, a request whose ``sentry-trace`` header says it is sampled is traced, and HARP adds
``sentry-trace`` and ``baggage`` headers to the requests it sends upstream. ``baggage`` tells the upstream the public
key of your DSN, the environment, the release, and your Sentry organization's id when the DSN's host starts with it
(``o<id>.``), besides the trace's identifiers and sampling. To stop tracing, remove the setting or set it to ``null``.


What Sentry receives
::::::::::::::::::::

**What Sentry receives is more sensitive than HARP's logs and storage: it can hold credentials that they hide. Give
access to the Sentry project only to people who may see those in clear.** Anything HARP proxies, logs or stores can be
in it. HARP's :ref:`redaction <storage-redaction>` does not apply to the requests described there: a value stored as
``REDACTED`` can reach Sentry in clear.

The lists below are examples of this rule, not its limits.

Errors
------

HARP sends an event for each request it fails to proxy, and for each record it logs at ``ERROR`` level or above, tied
to a request or not. An event can hold:

- **the request**: method, URL and query string, percent-decoded, and headers, ``Proxy-Authorization``,
  ``X-Auth-Token`` and your own included;
- **the exception**: its message, and its traceback with the surrounding source lines. A message can quote a header or
  a URL, such as a malformed header in an upstream's response. When the storage fails, it can quote the SQL statement
  with its parameters: request lines with their query string, upstream URLs;
- **what happened before it** (Sentry's breadcrumbs): log records from ``INFO`` level, URLs and query strings of
  upstream requests, SQL statements, and the PostgreSQL host, port, database and user. With ``LOGGING_SQL=info``, the
  statements come with their parameters: on PostgreSQL, request bodies and headers are among them;
- **the server**: host name, environment, release, installed packages with their versions.

Traces
------

With a :ref:`sample rate <sentry-tracing>` set, HARP sends a trace of each sampled request, successful ones and the
dashboard's included. It can hold the same description of the request and of the server, without the packages, the URL
and query string of the upstream request, the text of the SQL statements, and the database: its name (the file's path
on SQLite), and on PostgreSQL its host, port and user.

The requests HARP makes itself while it handles a sampled one are in its trace too. The webhooks of the
:doc:`notifications </apps/notifications/index>` are among them: their whole URL is sent, with the key or token that
lets anyone post to the channel. They also receive the ``sentry-trace`` and ``baggage`` headers.

Request counts
--------------

Without any error or trace, HARP still sends how many requests it received and how many had an error, with the
environment and the release.

What is left out
----------------

HARP keeps two things the SDK sends by default out of events, because settings such as ``storage.url`` can hold a
password: the command line (``sys.argv``), and the local variables of the frames in a traceback.

In the event of a request HARP failed to proxy, the description of the request has no body, and the values of the
headers with these names, in any case, are removed. The same values can still be elsewhere in the event, in an
exception message or a breadcrumb:

.. code-block:: text

    authorization  cookie  set-cookie  x-api-key  x-forwarded-for  x-real-ip
    set_cookie  x_api_key  x_forwarded_for  x_real_ip
    _csrf  _csrf_token  _session  _xsrf  aiohttp_session  api_key  apikey  auth  connect.sid  credentials  csrf
    csrf_token  csrftoken  ip_address  mysql_pwd  passwd  password  phpsessid  private_key  privatekey  remote_addr
    secret  session  sessionid  symfony  token  user_session  x_csrftoken  xsrf-token
