from typing import Annotated, Union

from pydantic import Discriminator

from .ignore import IgnoreLiveness, IgnoreLivenessSettings
from .inherit import InheritLiveness, InheritLivenessSettings
from .leaky_bucket import LeakyBucketLiveness, LeakyBucketLivenessSettings
from .naive import NaiveLiveness, NaiveLivenessSettings

LivenessSettings = Annotated[
    Union[
        IgnoreLivenessSettings,
        InheritLivenessSettings,
        LeakyBucketLivenessSettings,
        NaiveLivenessSettings,
    ],
    Discriminator("type"),
]

Liveness = Union[
    IgnoreLiveness,
    InheritLiveness,
    LeakyBucketLiveness,
    NaiveLiveness,
]


def build_liveness(settings) -> Liveness:
    """The liveness object implementing ``settings``, or ``NotImplementedError`` if its type cannot build one."""
    if not hasattr(settings, "build_impl"):
        raise NotImplementedError(
            f"Unsupported liveness type: {settings.type}. The underlying setting of type "
            f"{type(settings).__name__} must implement a build_impl method."
        )
    return settings.build_impl()
