import asyncio
import os
from urllib.parse import urlsplit

from asgiref.typing import ASGISendCallable
from http_router import InvalidMethodError, NotFoundError, Router
from httpx import AsyncClient
from pydantic import BaseModel

from harp import get_logger
from harp.controllers import RoutingController
from harp.errors import ConfigurationError
from harp.http import AlreadyHandledHttpResponse, HttpRequest, HttpResponse
from harp.typedefs import GlobalSettings
from harp.views.json import json, serialize
from harp_apps import dashboard
from harp_apps.contrib.sentry.browser import browser_dsn
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.types import IStorage

from ..security.auth import resolve_authentication
from ..settings import DashboardSettings
from .blobs import BlobsController
from .errors import api_error
from .metrics import METRICS_PATH, metrics_controller
from .overview import OverviewController
from .static import StaticFiles
from .system import SystemController
from .transactions import TransactionsController

logger = get_logger(__name__)

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: Values of Sec-Fetch-Site for a request the dashboard itself initiated (or a user typing the URL).
SAME_ORIGIN_FETCH_SITES = frozenset({"same-origin", "none"})

#: Sent on every dashboard response: never sniff a type, never render the dashboard in a frame, never leak a
#: dashboard URL to another site.
BASE_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}

#: What the built dashboard needs, nothing more. Emotion injects <style> elements, hence 'unsafe-inline' for styles
#: only; message bodies render images through blob: URLs.
DASHBOARD_CONTENT_SECURITY_POLICY = {
    "default-src": "'self'",
    "script-src": "'self'",
    "style-src": "'self' 'unsafe-inline'",
    "img-src": "'self' data: blob:",
    "font-src": "'self' data:",
    "connect-src": "'self'",
    "object-src": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    "frame-ancestors": "'none'",
}


def _content_security_policy(config: GlobalSettings) -> str:
    """The policy of the built dashboard, whose pages may also connect to Sentry when they report their errors there."""
    policy = dict(DASHBOARD_CONTENT_SECURITY_POLICY)
    if sentry := browser_dsn(config):
        policy["connect-src"] += f" {sentry.origin}"
    return "; ".join(f"{directive} {sources}" for directive, sources in policy.items())


def _send_with_headers(asgi_send: ASGISendCallable, headers: dict) -> ASGISendCallable:
    """Wraps an ASGI send callable to add the given headers to responses written directly to it (static assets),
    leaving any header the response already carries untouched."""

    async def send(message):
        if message["type"] == "http.response.start":
            present = {name.lower() for name, _ in message.get("headers", ())}
            extra = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
            message = {
                **message,
                "headers": [*message.get("headers", ()), *(h for h in extra if h[0] not in present)],
            }
        await asgi_send(message)

    return send


class DashboardController(RoutingController):
    name = "ui"

    storage: IStorage
    settings: DashboardSettings
    http_client: AsyncClient

    _ui_static_files = None
    _ui_devserver_proxy_controller = None
    _create_users_task = None

    #: Static directory to look for pre-built assets.
    static_build_path = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(dashboard.__file__)), "web"))

    #: The same for the dashboard being rebuilt, served under /next/.
    next_build_path = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(dashboard.__file__)), "web_next"))

    def __init__(
        self,
        storage: IStorage,
        settings: DashboardSettings,
        http_client: AsyncClient,
        router: Router = None,
        *,
        blobs: BlobsController,
        overview: OverviewController,
        system: SystemController,
        transactions: TransactionsController,
        global_settings: GlobalSettings = None,
    ):
        super().__init__(router=router, handle_errors=False)
        for controller in (blobs, overview, system, transactions):
            self._add_routes_of(controller)

        # context for usage in handlers
        self.http_client = http_client
        self.storage = storage
        self.settings = settings
        self._content_security_policy = _content_security_policy(global_settings or GlobalSettings())
        # without a login, an answer has nothing to report
        self._anonymous_content_security_policy = _content_security_policy(GlobalSettings())

        # the authentication actually enforced, which is not necessarily what is configured (see the security module)
        self._auth = resolve_authentication(self.settings.auth, f"{self.settings.host}:{self.settings.port}")

        # create users if they don't exist; keep a strong reference to the task, as the event loop
        # only holds a weak one and would let it be garbage-collected before completion.
        if self._auth:
            self._create_users_task = asyncio.create_task(self.storage.create_users_once_ready(self._auth.users))

        # UI is always initialized when the dashboard app is enabled
        # (the `enabled` setting controls whether the entire app loads)
        self._initialize_ui()

    def _add_routes_of(self, controller: RoutingController):
        for route in controller.router.routes():
            self.router.route(route.path, methods=route.methods)(route.target)

    def _initialize_ui(self):
        # controllers for delegating requests
        if self.settings.devserver.enabled and self.settings.devserver.port:
            self._ui_devserver_proxy_controller = self._create_ui_devserver_proxy_controller(
                port=self.settings.devserver.port
            )

        # the devserver is the one of the current dashboard: the build of the next one is served beside it. No build there
        # is no error, every path under /next/ is then not found.
        builds = {"/next": self.next_build_path}
        if not self._ui_devserver_proxy_controller:
            # if no devserver is configured and no static files are found, we can't serve the dashboard
            if not os.path.exists(self.static_build_path):
                raise ConfigurationError(
                    "Dashboard controller could not initiate because it got neither compiled assets nor a devserver "
                    "configuration. If you're using an editable install, make sure to run `make build-frontend` in the "
                    "target working copy, or start a frontend development server."
                )
            builds["/"] = self.static_build_path
        self._ui_static_files = StaticFiles(builds)

    def __repr__(self):
        features = {
            "api": True,
            "devserver": bool(self._ui_devserver_proxy_controller),
            # what serves /: the build under /next/ is there either way
            "static": not self._ui_devserver_proxy_controller,
        }
        return f"{type(self).__name__}({'+'.join(f for f in features if features[f])})"

    def _create_ui_devserver_proxy_controller(self, *, port):
        return HttpProxyController(
            Remote.from_settings_dict(
                {
                    "endpoints": [{"url": f"http://localhost:{port}/"}],
                    "liveness": {"type": "ignore"},
                }
            ),
            http_client=self.http_client,
            logging=False,
            name="dashboard-devserver",
        )

    def _is_static(self, path: str) -> bool:
        if path.startswith("/api/"):
            return False
        return not self._ui_devserver_proxy_controller or self._ui_static_files.covers(path)

    def _allowed_methods(self, path: str) -> list[str]:
        """The methods of the routes matching a path, whatever the method asked."""
        path = path.rstrip("/")
        return sorted(
            {method for route in self.router.routes() if route.match(path, "GET").path for method in route.methods}
        )

    async def __call__(self, request: HttpRequest, asgi_send: ASGISendCallable, *, transaction_id=None) -> HttpResponse:
        headers = self._security_headers()
        try:
            response = await self._handle(request, _send_with_headers(asgi_send, headers))
            if isinstance(response, (json, BaseModel)):
                # sub-controllers return models or view values: render them here, so they get the headers and the error envelope
                response = HttpResponse(serialize(response), content_type="application/json")
        except Exception:
            # static assets are never under /api/: their failures, send timeouts included, stay the kernel's business
            if not request.path.startswith("/api/"):
                raise
            logger.exception("Unhandled error in the dashboard API.")
            response = api_error(500, "Internal server error.")
        if isinstance(response, HttpResponse):
            if response.status == 401:
                headers = self._security_headers(anonymous=True)
            for name, value in headers.items():
                response.headers.setdefault(name, value)
        return response

    def _security_headers(self, *, anonymous: bool = False) -> dict:
        # the vite devserver relies on inline scripts, so only the built dashboard gets the content security policy
        if self._ui_devserver_proxy_controller:
            return BASE_SECURITY_HEADERS
        policy = self._anonymous_content_security_policy if anonymous else self._content_security_policy
        return {**BASE_SECURITY_HEADERS, "Content-Security-Policy": policy}

    @staticmethod
    def _is_same_origin(origin: str, host: str | None) -> bool:
        try:
            return urlsplit(origin).netloc == host
        except ValueError:  # not a valid URL, e.g. "http://["
            return False

    def _refuse_forged_request(self, request: HttpRequest) -> HttpResponse | None:
        """State-changing requests must come from the dashboard itself: JSON (which a cross-site form cannot send
        without a preflight) and never flagged cross-site by the browser."""
        if request.method in SAFE_METHODS:
            return None
        if request.headers.get("Sec-Fetch-Site", "same-origin") not in SAME_ORIGIN_FETCH_SITES:
            return api_error(403, "Cross-site request refused")
        origin = request.headers.get("Origin")
        if origin is not None and not self._is_same_origin(origin, request.headers.get("Host")):
            return api_error(403, "Cross-site request refused")
        if request.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            return api_error(415, "Content-Type must be application/json")
        return None

    async def _handle(self, request: HttpRequest, asgi_send: ASGISendCallable) -> HttpResponse:
        request.extensions.setdefault("user", None)

        if self._auth:
            current_auth = request.basic_auth

            if current_auth:
                request.extensions["user"] = await self._auth.acheck(current_auth[0], current_auth[1])

            if not request.extensions["user"]:
                return api_error(401, "Unauthorized", headers={"WWW-Authenticate": 'Basic realm="Harp Dashboard"'})

        if refusal := self._refuse_forged_request(request):
            return refusal

        if request.path == METRICS_PATH:
            return await metrics_controller()

        # Is this a prebuilt static asset? They are written straight to asgi_send, so this ties the controller to the
        # underlying webserver protocol.
        if self._is_static(request.path) and hasattr(request._impl, "asgi_receive"):
            await self._ui_static_files(request, asgi_send, request._impl.asgi_receive)
            return AlreadyHandledHttpResponse()

        try:
            return await super().__call__(request)
        except InvalidMethodError:
            allow = ", ".join(self._allowed_methods(request.path))
            return api_error(405, "Method not allowed.", headers={"Allow": allow})
        except NotFoundError:
            if self._ui_devserver_proxy_controller and not request.path.startswith("/api/"):
                return await self._ui_devserver_proxy_controller(request)

        return api_error(404, "Not found.")
