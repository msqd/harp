from typing import List, Optional

from pydantic import Field, HttpUrl, field_serializer, field_validator, model_validator

from harp.config import Configurable, Stateful
from harp.models.transactions import REMOTE_MAX_LENGTH
from harp_apps.proxy.constants import AVAILABLE_POOLS, CHECKING
from harp_apps.proxy.settings.liveness import InheritLiveness, InheritLivenessSettings, Liveness, LivenessSettings


class RemoteEndpointSettings(Configurable):
    """
    A ``HttpEndpoint`` is an instrumented target URL that a proxy will use to route requests. It is used as the
    configuration parser for ``proxy.endpoints[].remote.endpoints[]`` settings.

    .. code-block:: yaml

        url: "http://my-endpoint:8080"
        pools: [fallback]  # omit for default pool
        liveness:
          type: naive
          failure_threshold: 3
          success_threshold: 1
    """

    url: HttpUrl
    pools: List[str] = ["default"]
    liveness: LivenessSettings = Field(default_factory=InheritLivenessSettings)

    @field_validator("url")
    @classmethod
    def validate_url_length(cls, url: HttpUrl) -> HttpUrl:
        # Transactions record the remote in a column of this width: a longer one would fail their storage.
        if len(str(url)) > REMOTE_MAX_LENGTH:
            raise ValueError(f"The url must be at most {REMOTE_MAX_LENGTH} characters long.")
        return url

    @field_validator("pools")
    @classmethod
    def validate_pools(cls, pools: List[str]) -> List[str]:
        pools = set(pools)
        if not pools.issubset(AVAILABLE_POOLS):
            raise ValueError(f"Invalid pool names: {', '.join(pools.difference(AVAILABLE_POOLS))}.")
        return list(pools)

    @field_serializer("pools", when_used="json")
    @classmethod
    def serialize_in_order(cls, value: List[str]):
        return list(sorted(value))


class RemoteEndpoint(Stateful[RemoteEndpointSettings]):
    """Stateful version of a remote endpoint definition."""

    status: int = CHECKING
    failure_reasons: Optional[set] = None
    liveness: Liveness = Field(None, exclude=True)

    @model_validator(mode="after")
    def __initialize(self):
        if self.liveness is None and self.settings.liveness is not None:
            if self.settings.liveness.type == "inherit":
                self.liveness = InheritLiveness(settings=self.settings.liveness)
            elif hasattr(self.settings.liveness, "build_impl"):
                self.liveness = self.settings.liveness.build_impl()
            else:
                raise NotImplementedError(
                    f"Unsupported liveness type: {self.settings.liveness.type}. The underlying setting of type "
                    f"{type(self.settings.liveness).__name__} must implement a build_impl method."
                )
        return self

    def success(self) -> bool:
        """Returns a boolean indicating if a state change happened."""
        return self.liveness.success(self) if self.liveness else False

    def failure(self, reason: str = None):
        """Returns a boolean indicating if a state change happened."""
        return self.liveness.failure(self, reason) if self.liveness else False

    def reset_liveness(self):
        """Forget the failures accumulated by the liveness, on a return to UP or CHECKING."""
        if self.liveness:
            self.liveness.reset(self)
