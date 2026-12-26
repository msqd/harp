"""The dashboard API reference lists the routes the dashboard serves, no more and no less.

An entry of the page is a section whose title starts with its methods and its path, such as ``GET /api/system`` or
``PUT, DELETE /api/items/{id}``.
"""

import re
from pathlib import Path
from unittest.mock import AsyncMock

from docutils import nodes
from docutils.core import publish_doctree
from prometheus_client import CONTENT_TYPE_LATEST

from harp.config import ConfigurationBuilder
from harp.config.asdict import asdict
from harp.controllers import ProxyControllerResolver
from harp.http import HttpRequest
from harp_apps.dashboard.controllers.metrics import METRICS_PATH
from harp_apps.dashboard.settings import DashboardSettings

PAGE = Path(__file__).parent.parent / "docs" / "apps" / "dashboard" / "api.rst"

METHOD = r"(?:GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS)\b"
ENTRY_TITLE = re.compile(rf"(?P<methods>{METHOD}(?:\s*(?:,|\||/|and)\s*{METHOD})*)\s+(?P<path>/[^\s,]*)")


def _normalized(path: str) -> str:
    return path.rstrip("/") or "/"


def _listed_routes() -> set[tuple[str, str]]:
    # Sphinx roles and directives are unknown to docutils: their messages are silenced, the sections are all it takes
    doctree = publish_doctree(PAGE.read_text(), settings_overrides={"report_level": 5, "halt_level": 5})
    titles = (title.astext() for title in doctree.findall(nodes.title))
    return {
        (method, _normalized(entry["path"]))
        for entry in filter(None, map(ENTRY_TITLE.match, titles))
        for method in re.findall(METHOD, entry["methods"])
    }


async def _served_routes() -> set[tuple[str, str]]:
    system = await ConfigurationBuilder(
        {
            "applications": ["http_client", "storage", "harp_apps.dashboard"],
            "dashboard": asdict(DashboardSettings(auth={"type": "none"}, devserver={"enabled": True, "port": 5173})),
        },
        use_default_applications=False,
    ).abuild_system(validate_dependencies=False)
    settings = system.provider.get(DashboardSettings)
    controller = system.provider.get(ProxyControllerResolver).resolve_by_port(settings.port)

    routes = {(method, _normalized(route.path)) for route in controller.router.routes() for method in route.methods}
    # /metrics is answered before the router is asked: the controller itself is
    response = await controller(HttpRequest(path=METRICS_PATH), AsyncMock())
    if response.content_type == CONTENT_TYPE_LATEST:
        routes.add(("GET", METRICS_PATH))
    return routes


async def test_the_api_reference_lists_the_routes_the_dashboard_serves():
    served, listed = await _served_routes(), _listed_routes()

    assert sorted(served - listed) == [], "routes the page lacks"
    assert sorted(listed - served) == [], "routes the page lists, which do not exist"
