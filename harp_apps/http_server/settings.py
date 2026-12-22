from pydantic import Field

from harp.config import ApplicationSettingsMixin, Configurable


class HttpServerSettings(ApplicationSettingsMixin, Configurable):
    """Limits of the server, applied to every port it binds (the proxy ones and the dashboard's)."""

    #: Streams a client may keep open at once on one HTTP/2 connection. A compliant client honours the limit the server
    #: announces and waits for a free stream; one that ignores it and opens more loses the whole connection (GOAWAY,
    #: ``PROTOCOL_ERROR``). Each open stream may queue request data in memory before it is read, so a lower value
    #: bounds the memory one connection can take. Hypercorn's own default is 100.
    http2_max_concurrent_streams: int = Field(32, gt=0)

    #: Connections the operating system queues while the server has not accepted them yet (the ``listen`` backlog).
    #: Hypercorn has no cap on accepted connections: this only bounds the queue of those waiting to be accepted, past
    #: which the system refuses or delays new ones. Hypercorn's own default.
    backlog: int = Field(100, gt=0)
