"""The routes the dashboard serves, for the tests which hold something to account against them: the recorded answers
(``test_recorded_fixtures.py``) and the API reference (``tests/test_docs_dashboard_api.py``)."""

from harp.controllers import ProxyControllerResolver
from harp_apps.dashboard.settings import DashboardSettings


def normalized_path(path: str) -> str:
    return path.rstrip("/") or "/"


def router_routes(system) -> tuple[object, set[tuple[str, str]]]:
    """The dashboard controller of ``system``, and the ``(method, path)`` its router holds. ``/metrics`` is answered
    before the router is asked: it is not one of them."""
    settings = system.provider.get(DashboardSettings)
    controller = system.provider.get(ProxyControllerResolver).resolve_by_port(settings.port)
    routes = {(method, normalized_path(route.path)) for route in controller.router.routes() for method in route.methods}
    return controller, routes
