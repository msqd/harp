from functools import cached_property
from typing import Optional

from pydantic import ByteSize, Field, IPvAnyNetwork, field_validator, model_validator

from harp.settings import (
    DEFAULT_CLIENT_READ_TIMEOUT,
    DEFAULT_CLIENT_WRITE_TIMEOUT,
    DEFAULT_MIN_REQUEST_BODY_RATE,
    DEFAULT_MIN_RESPONSE_BODY_RATE,
    DEFAULT_REQUEST_BODY_GRACE_PERIOD,
)
from harp.config import ApplicationSettingsMixin, Configurable, Stateful
from harp_apps.storage.constants import DEFAULT_MAX_RECORDED_BODY_SIZE, TAG_NAME_MAX_LENGTH, TAG_VALUE_MAX_LENGTH

from ..budget import REQUEST_BODY_COPIES, RequestBodyBudget
from .endpoint import Endpoint, EndpointSettings
from .limits import UNLIMITED, ByteSizeOrUnlimited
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


#: Largest request body accepted by default (#2006).
DEFAULT_MAX_REQUEST_BODY_SIZE = 32 * 1024 * 1024

#: Bytes of request bodies held in memory at once by default, all requests together (#2006).
DEFAULT_REQUEST_BODY_BUDGET = 128 * 1024 * 1024

#: Percentage of the request body budget one client may hold by default (#2007).
DEFAULT_REQUEST_BODY_BUDGET_CLIENT_SHARE = 25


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

    #: Largest request body accepted, ``32MiB`` by default: a byte count or a size with its unit (``"10MiB"``), or
    #: ``unlimited`` (or ``null`` in YAML) to remove this cap: a body is then still bounded by half of
    #: ``request_body_budget``, and answered ``413`` above it. A declared ``Content-Length`` above it is answered ``413`` before the body is read, a
    #: chunked body is answered ``413`` as soon as it crosses it, and the request is never forwarded upstream. Each
    #: endpoint may set its own. A body is held in memory about twice, so twice the largest cap must fit in
    #: ``request_body_budget``.
    max_request_body_size: Optional[ByteSizeOrUnlimited] = ByteSize(DEFAULT_MAX_REQUEST_BODY_SIZE)

    #: Bytes of request bodies held in memory at once, all requests and endpoints together, ``128MiB`` by default: a
    #: byte count or a size with its unit. A body is charged about twice its size (the copies held in memory) as it
    #: arrives, and given back once its request is answered. A request whose body does not fit in what is left is
    #: answered ``503`` with ``Retry-After`` and ``Connection: close``, at once or as soon as it crosses the budget, and
    #: is never forwarded upstream.
    request_body_budget: ByteSize = Field(ByteSize(DEFAULT_REQUEST_BODY_BUDGET), gt=0)

    @field_validator("request_body_budget", mode="before")
    @classmethod
    def __refuse_an_unlimited_budget(cls, value):
        if isinstance(value, str) and value.strip().lower() == UNLIMITED:
            raise ValueError("request_body_budget cannot be unlimited: it is the memory bound, give it a size.")
        return value

    #: Percentage of ``request_body_budget`` the request bodies of one client may hold together, ``25`` by default, up
    #: to ``100``. A client over it is answered ``503`` with ``Retry-After`` and ``Connection: close`` while other
    #: clients are still admitted. A client's only body in flight is never held to it, only to the per-request cap and
    #: the budget. The client is the peer address, or the ``X-Forwarded-For`` address when the peer is in
    #: ``trusted_proxies``: behind a load balancer that is not trusted, every client is the balancer and shares one
    #: share. All HTTP/2 streams of a connection count for the same client. With ``max_request_body_size`` set to
    #: ``unlimited`` the share protects no one: a client's only body in flight is held to the budget alone, so one client
    #: can still take all of it with a single body.
    request_body_budget_client_share: float = Field(DEFAULT_REQUEST_BODY_BUDGET_CLIENT_SHARE, gt=0, le=100)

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
    #: Behind a trusted peer, the client holding a ``request_body_budget_client_share`` is the forwarded address.
    trusted_proxies: list[IPvAnyNetwork] = []

    #: Bounds on the tags clients set with ``x-harp-*`` request headers.
    tags: TagsSettings = TagsSettings()

    @model_validator(mode="after")
    def __check_caps_fit_in_the_budget(self):
        caps = [self.max_request_body_size] + [endpoint.max_request_body_size for endpoint in self.endpoints]
        # ``unlimited`` and ``null`` are bounded by half of the budget at runtime, there is nothing to fit.
        for cap in filter(lambda cap: isinstance(cap, int), caps):
            if cap * REQUEST_BODY_COPIES > self.request_body_budget:
                raise ValueError(
                    f"A max_request_body_size of {cap} bytes does not fit in request_body_budget "
                    f"({self.request_body_budget} bytes): a body is held {REQUEST_BODY_COPIES} times in memory, so "
                    f"raise request_body_budget to at least {cap * REQUEST_BODY_COPIES} bytes or lower the cap."
                )
        return self

    def max_request_body_size_of(self, endpoint: EndpointSettings) -> Optional[int]:
        """The cap in bytes on the request bodies of an endpoint, ``None`` for no cap of its own."""
        cap = self.max_request_body_size if endpoint.max_request_body_size is None else endpoint.max_request_body_size
        return int(cap) if isinstance(cap, int) else None


class Proxy(Stateful[ProxySettings]):
    @cached_property
    def endpoints(self) -> list[Endpoint]:
        return [Endpoint(settings=settings) for settings in self.settings.endpoints]

    @cached_property
    def request_body_budget(self) -> RequestBodyBudget:
        """The budget every endpoint's request bodies draw on."""
        limit = self.settings.request_body_budget
        return RequestBodyBudget(limit, client_share=int(limit * self.settings.request_body_budget_client_share / 100))
