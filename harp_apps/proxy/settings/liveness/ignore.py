from typing import Literal, Optional, override

from harp_apps.proxy.constants import CHECKING

from .base import BaseLiveness, BaseLivenessSettings, LivenessSubject


class IgnoreLivenessSettings(BaseLivenessSettings):
    type: Literal["ignore"]

    def build_impl(self):
        return IgnoreLiveness(settings=self)


class IgnoreLiveness(BaseLiveness[IgnoreLivenessSettings]):
    @override
    def success(self, subject: LivenessSubject) -> bool:
        """No score is tracked, so a success is enough to close a half-open (CHECKING) endpoint."""
        if subject.status == CHECKING:
            return self.set_status_as_up_if_necessary(subject)
        return False

    @override
    def failure(self, subject: LivenessSubject, reason: Optional[str] = None):
        return False
