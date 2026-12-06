Update Check Settings
=====================

.. tags:: settings

Examples
::::::::

Here is an example containing all default values for the ``update_check`` application settings.

.. code-block:: yaml

    update_check:
      enabled: true
      interval: 24h
      url: https://pypi.org/pypi/harp-proxy/json

Reference
:::::::::

Implementation (python): :class:`UpdateCheckSettings <harp_apps.update_check.settings.UpdateCheckSettings>`
