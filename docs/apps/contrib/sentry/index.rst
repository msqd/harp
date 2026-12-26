Sentry
======

.. tags:: applications

The ``harp_apps.contrib.sentry`` application reports proxy errors to `Sentry <https://sentry.io>`_ when a ``dsn``
is configured, and traces requests if you ask for it.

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


Tracing
:::::::

Tracing is off by default: no request is traced, not even one whose caller already sampled it, and HARP adds no
Sentry header to the requests it sends upstream. Set the share of requests to trace, from ``0`` to ``1``:

.. code-block:: yaml

    sentry:
      traces_sample_rate: 0.1

With any value, ``0`` included, a request whose ``sentry-trace`` header says it is sampled is traced, and HARP adds
``sentry-trace`` and ``baggage`` headers to the requests it sends upstream. ``baggage`` tells the upstream the public
key of your DSN, the environment and the release, besides the trace's identifiers and sampling. To stop tracing, remove the setting or set
it to ``null``.


Secrets are kept out of events
::::::::::::::::::::::::::::::

Settings can carry secrets (a database password in ``storage.url``), whether they come from the command line, a
configuration file or an environment variable. Events sent to Sentry never include:

- the command line (``sys.argv``), so a ``--set storage.url=...`` argument is not reported;
- the local variables of the frames in a traceback, where a setting loaded from a file or the environment may be held.

Exception messages are still sent as they are: do not put secrets in them.


What an error event holds
:::::::::::::::::::::::::

With a DSN set, the event for a failed request is sent with:

- its method, URL and query string, as received;
- its headers and their values, except those listed below: ``Proxy-Authorization``, ``X-Auth-Token`` and your own
  headers are sent as they are;
- the method, URL and query string of the request HARP sent upstream, without the URL's user name and password, and
  the SQL statements HARP ran for it, without their parameters;
- the exception, its traceback with the surrounding source lines, the host name, the environment, the release, and
  the installed packages with their versions.

The request body is not sent. The values of the headers with these names, in any case, are removed:

.. code-block:: text

    authorization  cookie  set-cookie  x-api-key  x-forwarded-for  x-real-ip
    set_cookie  x_api_key  x_forwarded_for  x_real_ip
    _csrf  _csrf_token  _session  _xsrf  aiohttp_session  api_key  apikey  auth  connect.sid  credentials  csrf
    csrf_token  csrftoken  ip_address  mysql_pwd  passwd  password  phpsessid  private_key  privatekey  remote_addr
    secret  session  sessionid  symfony  token  user_session  x_csrftoken  xsrf-token
