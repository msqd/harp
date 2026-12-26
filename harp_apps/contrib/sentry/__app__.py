from whistle import IAsyncEventDispatcher

from harp.config import Application, OnReadyEvent
from harp_apps.proxy.events import EVENT_PROXY_ERROR, ProxyErrorEvent

from .settings import SentrySettings


async def on_proxy_error(event: ProxyErrorEvent):
    import sentry_sdk

    sentry_sdk.capture_exception(event.error.exception)


def init_sentry(dsn: str, *, traces_sample_rate: float | None = None, **options):
    import sentry_sdk
    from sentry_sdk.integrations.argv import ArgvIntegration

    if traces_sample_rate is None:
        # Or the SDK would still add its trace headers to the requests HARP sends upstream.
        options["trace_propagation_targets"] = []

    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=traces_sample_rate,
        # Secrets travel on the command line (--set storage.url=...) and in local variables of failing frames.
        disabled_integrations=[ArgvIntegration()],
        include_local_variables=False,
        **options,
    )


async def on_ready(event: OnReadyEvent):
    settings = event.provider.get(SentrySettings)
    if not settings.dsn:
        return

    from sentry_sdk.integrations.asgi import SentryAsgiMiddleware

    init_sentry(settings.dsn.get_secret_value(), traces_sample_rate=settings.traces_sample_rate)
    event.asgi_app = SentryAsgiMiddleware(event.asgi_app)
    event.provider.get(IAsyncEventDispatcher).add_listener(EVENT_PROXY_ERROR, on_proxy_error)


application = Application(
    on_ready=on_ready,
    settings_type=SentrySettings,
)
