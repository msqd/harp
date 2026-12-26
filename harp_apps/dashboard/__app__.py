"""
Dashboard Application

"""

from os.path import dirname
from pathlib import Path

from harp.config import Application, OnBindEvent, OnBoundEvent

from .controllers.metrics import metrics_port_controller
from .settings import DashboardSettings


async def on_bind(event: OnBindEvent):
    # Load service definitions, bound to our settings.
    event.container.load(
        Path(dirname(__file__)) / "services.yml",
        bind_settings=event.settings["dashboard"],
    )


async def on_bound(event: OnBoundEvent):
    # Add our controller to the controller resolver, using the configured dashboard port. This is what will actually
    # make the server to route requests to the dashboard controller when an incoming request is received on the
    # dashboard port.
    settings = event.provider.get(DashboardSettings)
    event.resolver.add_controller(
        event.provider.get("dashboard.controller"),
        name="dashboard",
        port=settings.port,
        host=settings.host,
    )

    metrics_port = settings.metrics_port
    if metrics_port:
        event.resolver.add_controller(metrics_port_controller, name="metrics", port=metrics_port)


application = Application(
    dependencies=["storage"],
    settings_type=DashboardSettings,
    on_bind=on_bind,
    on_bound=on_bound,
)
