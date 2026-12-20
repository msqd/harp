Update check
============

.. versionadded:: 0.14

HARP looks for newer stable releases of itself and says so in its log, so that an old instance does not run unnoticed
while a fix exists. This is not telemetry: it is one anonymous ``GET`` for a public document, and nothing about your
instance is sent.

What is sent
::::::::::::

- One ``GET`` request to ``https://pypi.org/pypi/harp-proxy/json`` (the public PyPI listing of HARP releases), every 24
  hours by default (``interval`` is configurable, 1 hour at least), the first one right after the server starts.
- The only headers HARP sets are ``User-Agent: harp-update-check`` and ``Accept-Encoding: identity`` (no compression).
  httpx, the HTTP client, adds its own ``Host``, ``Accept`` and ``Connection`` headers.
  No version, no instance identifier, no configuration, no body, no query string, no cookie.
- Like any HTTP client, it needs to open a connection, so PyPI sees the IP address the request leaves from. It honours
  the ``HTTPS_PROXY`` and ``NO_PROXY`` environment variables: use them to send it through your egress proxy.
- The timeout is 3 seconds and bounds the whole check, however slowly the server answers. There is no retry, and the
  response is read up to 1 MiB, as sent: it is never decompressed, and a response that still declares a
  ``Content-Encoding`` other than ``identity`` fails the check.

When the request fails (offline, timeout, invalid answer), HARP logs it at ``DEBUG`` level (the error type and a short
message, never the response), keeps the last good result, and carries on: the proxy is never affected.

What you get
::::::::::::

- An ``INFO`` log line per newly seen version: the highest patch of your ``X.Y`` line, and the latest release overall,
  each only when newer than the running version. The line gives the version, a link to the release notes and the command
  to update: ``pip install -U harp-proxy`` for the latest release, ``pip install -U harp-proxy==<version>`` for a patch
  that is not the latest, or the image tag to pull when ``HARP_DISTRIBUTION=docker`` (set in the
  official image).
- ``update`` in ``GET /api/system``: ``enabled``, ``current``, ``latest``, ``latest_patch`` and ``checked_at``.
- An "Update available" pill in the dashboard header, next to the running version, linking the release notes of each
  newer version. It is absent when nothing is newer or the check is disabled.
- The ``harp_update_available{kind="patch|latest", version="..."}`` gauge on ``/metrics``, ``1`` while that version is
  available. Whoever can scrape ``/metrics`` thus learns that the instance is behind.

Development builds, local builds (``+...``) and pre-releases never check.

How to turn it off
::::::::::::::::::

Any of these makes no request at all:

- ``update_check.enabled: false`` in the configuration (HARP logs the usual "application disabled" warning),
- removing ``update_check`` from the ``applications`` list (or ``--disable update_check``),
- the ``HARP_NO_UPDATE_CHECK=1`` environment variable.

.. code-block:: yaml

    update_check:
      enabled: false

For an instance that cannot reach PyPI but may reach a mirror, set ``update_check.url`` to a document in the same format.
See :doc:`/apps/update_check/index`.
