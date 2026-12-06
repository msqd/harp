import asyncio
import warnings
from collections import Counter, deque
from typing import ClassVar, Iterable, List, Mapping, Optional

from pydantic.json_schema import SkipJsonSchema
from pydantic import Field, computed_field, field_serializer, field_validator, model_validator

from harp import get_logger
from harp.config import Configurable, Stateful
from harp.utils.background import is_event_loop_running
from harp.utils.urls import normalize_url
from harp_apps.proxy.adapters import metric_url
from harp_apps.metrics.constants import PROXY_ENDPOINT_STATE_CHANGES, PROXY_ENDPOINT_UP, PROXY_POOL_SIZE
from harp_apps.proxy.constants import (
    ALL_BREAK_ON_VALUES,
    BREAK_ON_NETWORK_ERROR,
    BREAK_ON_UNHANDLED_EXCEPTION,
    CHECKING,
    DEFAULT_POOL,
    DOWN,
    FALLBACK_POOL,
    UP,
)

from ..liveness import IgnoreLiveness, IgnoreLivenessSettings, InheritLivenessSettings, Liveness, LivenessSettings
from ..liveness.base import BaseLiveness
from .endpoint import RemoteEndpoint, RemoteEndpointSettings
from .probe import RemoteProbe, RemoteProbeSettings

logger = get_logger(__name__)

STATE_NAMES = {UP: "UP", DOWN: "DOWN", CHECKING: "CHECKING"}

__all__ = [
    "Remote",
    "RemoteEndpoint",
    "RemoteEndpointSettings",
    "RemoteProbe",
    "RemoteProbeSettings",
    "RemoteSettings",
]


class BaseRemoteSettings(Configurable):
    #: Minimum number of active endpoints to (try to) keep in the pool.
    min_pool_size: int = 1

    #: Events triggering the circuit breaker.
    break_on: list[str] = [BREAK_ON_NETWORK_ERROR, BREAK_ON_UNHANDLED_EXCEPTION]

    #: Delay after which endpoints that are marked as down will be checked again.
    check_after: float = 10.0

    @field_validator("break_on")
    @classmethod
    def __validate_break_on(cls, value: list) -> list:
        value = set(value)
        if not value.issubset(ALL_BREAK_ON_VALUES):
            raise ValueError(f"Invalid break_on values: {value}")
        return list(value)

    @field_serializer("break_on", when_used="json")
    @classmethod
    def __serialize_break_on(cls, value: Iterable[str]):
        return list(sorted(value))


class RemoteSettings(BaseRemoteSettings):
    """
    A ``HttpRemote`` is a collection of endpoints that a proxy will use to route requests. It is used as the
    configuration parser for ``proxy.endpoints[].remote`` settings.

    .. code-block:: yaml

        min_pool_size: 1
        endpoints:
          # see HttpEndpoint
          - ...
        probe:
          # see HttpProbe
          ...
    """

    endpoints: list[RemoteEndpointSettings] = None
    probe: Optional[RemoteProbeSettings] = None
    liveness: LivenessSettings = InheritLivenessSettings()

    def __getitem__(self, item):
        item = normalize_url(item)
        for endpoint in self.endpoints:
            if str(endpoint.url) == item:
                return endpoint
        raise KeyError(f'Endpoint "{item}" not found.')


class Remote(Stateful[RemoteSettings]):
    #: Default liveness object to use when the remote is set to inherit the liveness object.
    DEFAULT_LIVENESS: ClassVar[BaseLiveness] = IgnoreLiveness(settings=IgnoreLivenessSettings())

    #: Name of the currently used pool. This does not mean that all urls come from this pool, as the fallback pool may
    #: be active although some urls from default pool are still available.
    current_pool_name: str = DEFAULT_POOL

    #: Name of the endpoint this remote belongs to, labelling its metrics. A remote without one exposes none.
    name: SkipJsonSchema[Optional[str]] = Field(None, exclude=True)

    #: Probe reference
    probe: Optional[RemoteProbe] = None

    #: Liveness
    liveness: Liveness = Field(None, exclude=True)

    #: Current pool deque contains the list of available URLs, from least recently used to most recently used. It will
    #: be rotated on each request to implement a naive round-robin strategy.
    _current_pool: deque[RemoteEndpoint] = None

    #: Remote endpoints with current status.
    _endpoints: Mapping[str, RemoteEndpoint] = None

    #: Last state exposed as metrics, by ``_endpoints`` key, to count transitions whatever changed them.
    _exposed_states: dict[str, int] = None

    #: Metric label of each endpoint, by ``_endpoints`` key.
    _metric_label_by_key: dict[str, str] = None

    @computed_field
    @property
    def current_pool(self) -> List[str]:
        return [str(endpoint.settings.url) for endpoint in self._current_pool]

    @computed_field
    @property
    def endpoints(self) -> List[RemoteEndpoint]:
        return list(self._endpoints.values())

    @model_validator(mode="after")
    def __initialize(self):
        self._endpoints = {
            normalize_url(str(endpoint_settings.url)): RemoteEndpoint(settings=endpoint_settings)
            for endpoint_settings in (self.settings.endpoints or ())
        }
        self._current_pool = deque()
        self.probe = RemoteProbe(settings=self.settings.probe) if self.settings.probe else None

        # build our liveness object, or use default if it is set to inherit
        if self.settings.liveness.type == "inherit":
            self.liveness = self.DEFAULT_LIVENESS
        else:
            if not hasattr(self.settings.liveness, "build_impl"):
                raise NotImplementedError(
                    f"Unsupported liveness type: {self.settings.liveness.type}. The underlying setting of type "
                    f"{type(self.settings.liveness).__name__} must implement a build_impl method."
                )
            self.liveness = self.settings.liveness.build_impl()

        # replace the endpoint liveness object by ours if it is set to inherit
        for url, endpoint in self._endpoints.items():
            if endpoint.liveness.settings.type == "inherit":
                endpoint.liveness = self.liveness

        # set the initial pool of available remote endpoints
        self.refresh()
        return self

    def __getitem__(self, url: str) -> RemoteEndpoint:
        return self._endpoints[normalize_url(url)]

    def _metric_labels(self) -> dict[str, str]:
        """Metric label of each endpoint, by ``_endpoints`` key. Urls that only differ by credentials, query,
        fragment or params would share one, so they get a ``(n)`` suffix, n being their position among them."""
        labels = {key: metric_url(str(endpoint.settings.url)) for key, endpoint in self._endpoints.items()}
        counts = Counter(labels.values())
        positions: Counter[str] = Counter()
        for key, label in labels.items():
            if counts[label] > 1:
                positions[label] += 1
                labels[key] = f"{label} ({positions[label]})"
        return labels

    def refresh(self):
        """Recompute the current pool of endpoints."""
        refreshed: deque[RemoteEndpoint] = deque()
        for endpoint in self._endpoints.values():
            if DEFAULT_POOL in endpoint.settings.pools and endpoint.status >= CHECKING:
                refreshed.append(endpoint)

        if len(refreshed) < self.settings.min_pool_size:
            for endpoint in self._endpoints.values():
                if FALLBACK_POOL in endpoint.settings.pools and endpoint.status >= CHECKING:
                    self.current_pool_name = FALLBACK_POOL
                    refreshed.append(endpoint)
        else:
            self.current_pool_name = DEFAULT_POOL

        self._current_pool = refreshed
        self._expose_metrics()
        self._schedule_recovery()

    def _expose_metrics(self):
        """Publish the state of each url and the size of each pool, counting the transitions since last time.

        Labels come from the configuration only: the endpoint name, its urls without credentials, query, fragment or
        params, the two pool names."""
        if self.name is None:
            return
        if self._exposed_states is None:
            self._exposed_states = {}
        if self._metric_label_by_key is None:
            self._metric_label_by_key = self._metric_labels()
            for label, count in Counter(metric_url(str(e.settings.url)) for e in self._endpoints.values()).items():
                if count > 1:
                    logger.warning(
                        "Several urls of an endpoint differ only by credentials, query, fragment or params: "
                        "their metrics are labelled with a (n) suffix in configuration order.",
                        endpoint=self.name,
                        urls=count,
                        label=label,
                    )
        for key, endpoint in self._endpoints.items():
            url = self._metric_label_by_key[key]
            previous = self._exposed_states.get(key)
            if previous is not None and previous != endpoint.status:
                PROXY_ENDPOINT_STATE_CHANGES.labels(
                    self.name, url, STATE_NAMES[previous], STATE_NAMES[endpoint.status]
                ).inc()
            self._exposed_states[key] = endpoint.status
            PROXY_ENDPOINT_UP.labels(self.name, url).set(1 if endpoint.status == UP else 0)
        for pool in (DEFAULT_POOL, FALLBACK_POOL):
            size = sum(
                1
                for endpoint in self._endpoints.values()
                if pool in endpoint.settings.pools and endpoint.status >= CHECKING
            )
            PROXY_POOL_SIZE.labels(self.name, pool).set(size)

    def _schedule_recovery(self):
        """Whatever took an endpoint DOWN (liveness, probe, dashboard), it goes back to CHECKING after check_after."""
        for url, endpoint in self._endpoints.items():
            pending = getattr(endpoint, "_delayed_set_checking", None)
            if endpoint.status != DOWN:
                if pending:
                    pending.cancel()
                    del endpoint._delayed_set_checking
                continue
            if (pending and not pending.done()) or not is_event_loop_running():
                continue

            async def delayed_set_checking(url=url, endpoint=endpoint):
                await asyncio.sleep(self.settings.check_after)
                del endpoint._delayed_set_checking
                if endpoint.status == DOWN:
                    self.set_checking(url)

            try:
                endpoint._delayed_set_checking = asyncio.create_task(delayed_set_checking())
            except RuntimeError as exc:
                warnings.warn(f"Failed to schedule delayed checking state: {exc}")

    def get_url(self) -> str:
        """Get next candidate url from the current pool, then rotate."""
        try:
            return str(self._current_pool[0].settings.url)
        except IndexError as exc:
            raise IndexError("No available URLs for remote.") from exc

        finally:
            self._current_pool.rotate(-1)

    def is_break_status(self, status: int) -> bool:
        """Whether a response with this http status code is a failure for the circuit breaker (see ``break_on``)."""
        return ("http_5xx" in self.settings.break_on and 500 <= status < 600) or (
            "http_4xx" in self.settings.break_on and 400 <= status < 500
        )

    def notify_url_status(self, url, status):
        """
        Take into account a http status code to update the status of the url. Behaviour differs depending on the
        instance configuration (some considers 5xx as down, some ignores non-network errors).
        """
        if self.is_break_status(status):
            changed = self[url].failure(f"HTTP_{status}")
        elif self[url].status == DOWN:
            # A response in flight when the endpoint went DOWN does not bring it back: check_after (or a probe) does.
            changed = False
        else:
            changed = self[url].success()
        if changed:
            self.refresh()

    def set_down(self, url):
        self[url].status = DOWN
        self.refresh()

    def set_checking(self, url):
        self[url].status = CHECKING
        self[url].reset_liveness()
        self.refresh()

    def set_up(self, url):
        self[url].status = UP
        self[url].reset_liveness()
        self.refresh()

    async def check(self):
        """Uses the probe (luke), to check the health of each urls. It is also done on fallback and inactive urls, to
        ensure that they are ready in case we need them."""
        if self.probe is None:
            return

        state_changed = False

        async with self.probe.async_client() as client:
            for endpoint in self._endpoints.values():
                url_state_changed = await self.probe.check(client, endpoint)
                state_changed |= url_state_changed

        if state_changed:
            self.refresh()

    async def check_forever(self):
        while True:
            try:
                await self.check()
            except Exception as exc:
                logger.error("Failed to check remote health", error=str(exc))
            await asyncio.sleep(self.probe.settings.interval)
