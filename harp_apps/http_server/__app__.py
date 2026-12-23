from harp.config import Application

from .settings import HttpServerSettings

# The settings are read by the server adapter (``harp.config.adapters.hypercorn``) when it starts serving.
application = Application(
    dependencies=[],
    settings_type=HttpServerSettings,
)
