Update Check
============

.. tags:: applications

.. versionadded:: 0.14

The ``harp_apps.update_check`` application tells you when a newer stable release of HARP exists. Once the server is
started, it asks PyPI for the list of releases in the background, then again every ``interval``. It never delays the
startup nor a request, and it only runs when the server runs (``harp-proxy server``), never for other commands.

It reports, each only when newer than the running version:

- the highest patch of the running ``X.Y`` line (for example ``0.13.2`` when you run ``0.13.0``),
- the latest release overall.

Yanked releases, pre-releases, development builds and unparsable versions are ignored. A development, local or
pre-release build never checks.

The log gets one ``INFO`` line per newly seen version, with the release notes link and how to install it
(``pip install -U harp-proxy`` for the latest release, ``pip install -U harp-proxy==<version>`` for a patch that is not the latest, or the image tag when running the official Docker image). The result is also reported
by ``GET /api/system`` (``update``) and by the ``harp_update_available`` Prometheus gauge.

Settings
::::::::

``interval``
    Time between two checks: a number of seconds, or a duration like ``90m``, ``24h`` or ``1d``, at least ``1h`` (a shorter one is refused when the configuration is loaded). Default ``24h``.

``url``
    The JSON document listing the releases, in the format of the PyPI JSON API. Default
    ``https://pypi.org/pypi/harp-proxy/json``. Point it to a mirror if the instance cannot reach PyPI.

``enabled``
    Set to ``false`` to disable the application (HARP then logs the usual "application disabled" warning). Default ``true``.

See the :doc:`settings reference <settings>`, and :doc:`/operate/update-check` for what is sent and how to turn the
check off.

.. toctree::
    :hidden:
    :maxdepth: 1

    Internals </reference/apps/harp_apps.update_check>
