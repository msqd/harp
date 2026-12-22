from functools import cached_property
from typing import Optional

from pydantic import ByteSize, Field, IPvAnyNetwork

from harp.settings import (
    DEFAULT_CLIENT_READ_TIMEOUT,
    DEFAULT_CLIENT_WRITE_TIMEOUT,
    DEFAULT_MIN_REQUEST_BODY_RATE,
    DEFAULT_MIN_RESPONSE_BODY_RATE,
    DEFAULT_REQUEST_BODY_GRACE_PERIOD,
)
from harp.config import ApplicationSettingsMixin, Configurable, Stateful
from harp_apps.storage.constants import DEFAULT_MAX_RECORDED_BODY_SIZE, TAG_NAME_MAX_LENGTH, TAG_VALUE_MAX_LENGTH

from .endpoint import Endpoint, EndpointSettings
from .remote import Remote, RemoteEndpoint, RemoteEndpointSettings, RemoteProbe, RemoteProbeSettings, RemoteSettings

__all__ = [
    "Endpoint",
    "EndpointSettings",
    "Proxy",
    "ProxySettings",
    "Remote",
    "RemoteEndpoint",
    "RemoteEndpointSettings",
    "RemoteProbe",
    "RemoteProbeSettings",
    "RemoteSettings",
    "TagsSettings",
]


class BaseProxySettings(Configurable):
    pass


class TagsSettings(Configurable):
    """Bounds on the tags a client sets with ``x-harp-*`` request headers. A tag over a bound is dropped, never the
    request."""

    #: Tags kept per transaction: the first ones in request header order.
    max_count: int = Field(20, gt=0)

    #: Longest tag name kept, in characters.
    max_name_length: int = Field(TAG_NAME_MAX_LENGTH, gt=0, le=TAG_NAME_MAX_LENGTH)

    #: Longest tag value kept, in characters.
    max_value_length: int = Field(TAG_VALUE_MAX_LENGTH, gt=0, le=TAG_VALUE_MAX_LENGTH)


class ProxySettings(ApplicationSettingsMixin, BaseProxySettings):
    """
    Configuration parser for ``proxy`` settings.

    .. code-block:: yaml

        endpoints:
          # see ProxyEndpoint
          - ...

    """

    endpoints: list[EndpointSettings] = []

    #: How much of a request or response body is recorded, at most: a byte count or a size with its unit (``"1MiB"``). A
    #: longer body is still sent whole, recorded truncated and marked ``truncated-request-body`` or
    #: ``truncated-response-body``; a response is also not stored in the http cache.
    max_recorded_body_size: ByteSize = Field(ByteSize(DEFAULT_MAX_RECORDED_BODY_SIZE), gt=0)

    #: Largest request body accepted, unset (no limit) by default: a byte count or a size with its unit (``"10MiB"``). A declared
    #: ``Content-Length`` above it is answered ``413`` before the body is read, a chunked body is answered ``413`` as
    #: soon as it crosses it, and the request is never forwarded upstream. Each endpoint may set its own.
    max_request_body_size: Optional[ByteSize] = Field(None, gt=0)

    #: Seconds a client may stay silent in the middle of a request body before it is answered ``408``, disconnected,
    #: and its request is never forwarded upstream. Each silence is timed on its own: a client sending a byte at shorter
    #: intervals is not cut (see ``min_request_body_rate``). Does not apply to a response being sent.
    client_read_timeout: float = Field(DEFAULT_CLIENT_READ_TIMEOUT, gt=0)

    #: Bytes per second (or a size with its unit: ``"1KiB"``) a request body must average once
    #: ``request_body_grace_period`` is over. A slower client is answered ``408`` and disconnected, and its request is
    #: never forwarded upstream. A faster client gets ahead of the rate by ``client_read_timeout`` seconds at most.
    #: ``0`` disables the check.
    min_request_body_rate: ByteSize = Field(ByteSize(DEFAULT_MIN_REQUEST_BODY_RATE), ge=0)

    #: Seconds during which a request body is not held to ``min_request_body_rate``.
    request_body_grace_period: float = Field(DEFAULT_REQUEST_BODY_GRACE_PERIOD, ge=0)

    #: Seconds a client may take to accept each part of a response (64 KiB at most), on top of the time the part, what
    #: the server buffers ahead of it (96 KiB) and 1 MiB of the kernel's socket send buffer take at
    #: ``min_response_body_rate``: a client that stops reading is cut after about 20 minutes with the defaults. A cut
    #: response ends there, the connection is reset (HTTP/1.1) or the stream reset (HTTP/2), and the transaction is
    #: recorded with the ``client-disconnected`` marker. A connection closed while it holds bytes its client did not
    #: take is reset once they waited this long plus the time 1120 KiB take at ``min_response_body_rate``. Applies to
    #: every port, the dashboard's static files included.
    client_write_timeout: float = Field(DEFAULT_CLIENT_WRITE_TIMEOUT, gt=0)

    #: Bytes per second (or a size with its unit: ``"1KiB"``) setting the deadline of each part of a response, see
    #: ``client_write_timeout``: a client that stops reading is cut after about 20 minutes with the defaults. It is not
    #: a floor on the rate a client reads at: an HTTP/2 client keeping a small flow control window is not cut at about
    #: 54 bytes per second with the defaults. A client reading at this rate over HTTP/1.1, or over HTTP/2 with a large
    #: window (browsers, curl and Go open several MiB), may be cut: the kernel may hold more than the 1 MiB counted
    #: (Linux: up to ``net.ipv4.tcp_wmem``'s limit, 4 MiB by default), so such a client needs about 1.4 KiB/s with the
    #: defaults, up to one and a half times this rate with other settings, and more where ``tcp_wmem`` was raised. What a
    #: slow client holds in memory stays bounded per connection either way. ``0`` gives each part
    #: ``client_write_timeout`` alone.
    min_response_body_rate: ByteSize = Field(ByteSize(DEFAULT_MIN_RESPONSE_BODY_RATE), ge=0)

    #: CIDR ranges (``"10.0.0.0/8"``, ``"fd00::/8"``, or a single address) of the proxies in front of HARP. The
    #: ``X-Forwarded-For``, ``Forwarded`` and ``X-Real-IP`` headers of a peer outside these ranges are stripped, a
    #: trusted peer's are kept. The peer address is appended to ``X-Forwarded-For`` and ``Forwarded`` in both cases.
    trusted_proxies: list[IPvAnyNetwork] = []

    #: Bounds on the tags clients set with ``x-harp-*`` request headers.
    tags: TagsSettings = TagsSettings()


class Proxy(Stateful[ProxySettings]):
    @cached_property
    def endpoints(self) -> list[Endpoint]:
        return [Endpoint(settings=settings) for settings in self.settings.endpoints]
