import pytest
import sentry_sdk
from sentry_sdk.transport import Transport


class SinkTransport(Transport):
    """Local Sentry sink, keeps everything it is asked to send."""

    def __init__(self, options=None):
        super().__init__(options)
        self.events = []
        self.transactions = []

    def capture_envelope(self, envelope):
        for item in envelope.items:
            if item.headers.get("type") == "event":
                self.events.append(item.payload.json)
            elif item.headers.get("type") == "transaction":
                self.transactions.append(item.payload.json)


@pytest.fixture
def sink(monkeypatch):
    """The SDK really initialises, but sends to a local sink, and is reset afterwards."""
    transport = SinkTransport()
    transport.inits = []
    init = sentry_sdk.init

    def init_with_sink(*args, **options):
        transport.inits.append(options)
        return init(*args, **{**options, "transport": transport})

    monkeypatch.setattr(sentry_sdk, "init", init_with_sink)
    yield transport
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)
