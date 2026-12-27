from datetime import datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field, RootModel

from .base import Number, _Response, absent_when_none


class SystemPutProxyInput(BaseModel):
    endpoint: str
    action: Literal["up", "down", "checking"]
    index: int = Field(ge=0)


class DevelopmentOnlySetting(_Response):
    """A setting that is fine on a laptop and unsafe in production."""

    name: str
    message: str


class SystemUpdate(_Response):
    enabled: bool
    current: str
    latest: str | None
    latest_patch: str | None
    checked_at: str | None


class System(_Response):
    version: str
    revision: str
    user: str | None
    development_only_settings: list[DevelopmentOnlySetting]
    update: SystemUpdate
    #: Where the pages report their own errors, without the secret part a DSN may have. Left out without one.
    sentry_dsn: str | None = absent_when_none()


class SystemDependencies(_Response):
    #: Version of each installed Python package.
    python: dict[str, str]


class SystemSettings(RootModel):
    """The settings of every application, secrets masked: an open object."""

    __response_model__: ClassVar[bool] = True

    root: dict[str, Any]


class SystemStorage(_Response):
    #: The storage settings that were set, secrets masked.
    settings: dict[str, Any]
    #: Items in storage, as of the last sample: empty until the janitor has taken one.
    counts: dict[str, int | None]
    sampled_at: dict[str, datetime]
    #: Seconds between two samples, ``null`` without janitor.
    period: int | None


class ProxyEndpointSettings(_Response):
    name: str
    port: int | None
    description: str | None


class ProxyLivenessUnscored(_Response):
    type: Literal["ignore", "inherit"]


class ProxyLivenessNaive(_Response):
    type: Literal["naive"]
    failure_threshold: int
    success_threshold: int


class ProxyLivenessLeaky(_Response):
    type: Literal["leaky"]
    #: ``null``, like every float setting, when it is infinite or not a number.
    rate: Number | None
    capacity: Number | None
    threshold: Number | None


class ProxyRemoteEndpointSettings(_Response):
    url: str
    pools: list[str]
    liveness: ProxyLivenessUnscored | ProxyLivenessNaive | ProxyLivenessLeaky


class ProxyRemoteEndpoint(_Response):
    settings: ProxyRemoteEndpointSettings
    #: -1 is down, 0 checking, 1 up.
    status: int
    failure_reasons: list[str] | None


class ProxyProbeSettings(_Response):
    method: str
    path: str
    headers: dict[str, str]
    #: ``null`` when infinite or not a number, as ``timeout``.
    interval: Number | None
    timeout: Number | None
    verify: bool


class ProxyProbe(_Response):
    settings: ProxyProbeSettings


class ProxyRemoteSettings(_Response):
    min_pool_size: int
    break_on: list[str]
    #: ``null`` when infinite or not a number.
    check_after: Number | None


class ProxyRemote(_Response):
    settings: ProxyRemoteSettings
    current_pool_name: str
    probe: ProxyProbe | None
    current_pool: list[str]
    endpoints: list[ProxyRemoteEndpoint]


class ProxyEndpoint(_Response):
    settings: ProxyEndpointSettings
    remote: ProxyRemote | None


class SystemProxy(_Response):
    endpoints: list[ProxyEndpoint]
