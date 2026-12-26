System
======

The «System» navigation item shows various informations about the currently running instance. It will help operators and developers
to understand how the running instance is configured.

You probably don't need those informations unless you know what you are looking for.

Settings
::::::::

The system settings tab (default) shows the current configuration.

.. figure:: images/system-settings.png

Secrets are masked (``***``) in this tab, in ``GET /api/system/settings``, in ``harp-proxy system config`` and in
``harp-proxy system services``. A setting is masked because of its type, not its name:

- notification webhook URLs (``notifications.slack_webhook_url``, ``notifications.google_chat_webhook_url``), the Sentry
  ``dsn``, the values of the ``proxy.endpoints[].remote.probe.headers`` and the passwords of the dashboard users are
  masked entirely;
- in any URL, except one written in a rule's source, the password of every host of the authority
  (``user:password@host``), the username of an HTTP(S) URL that has no password (it is sent as the Basic auth username, so it often is a token) and the query parameters that
  usually carry a secret (``password``, ``key``, ``api_key``, ``token``, ``access_token``, ``secret``, ``auth``,
  ``signature``...) are masked.

Passing ``--unsecure`` to ``harp-proxy system config`` shows everything. A secret that lives in a free-form string
setting, outside of those rules, can not be recognized: this is the reason why the output deserves a glance before it
goes into a public bug report.


Storage
:::::::

The storage tab shows detailed informations about the current storage, including some usage metrics.

.. figure:: images/system-storage.png

The counts are sampled by the janitor, not computed when the tab opens. ``GET /api/system/storage`` returns them in
``counts``, the time each one was sampled in ``sampled_at`` (same keys, ISO 8601), and the seconds between two samples in
``period`` (``janitor.period``, ``null`` when the janitor is not enabled: nothing samples the counts then). The first sample is taken at startup: a transactions count of 0 means no traffic had
been recorded as of its ``sampled_at``.


Dependencies
::::::::::::

The dependencies tab shows the installed python dependencies.

.. figure:: images/system-dependencies.png
