import re

from pydantic import Field, field_validator

from harp.config import ApplicationSettingsMixin, Configurable

#: Where releases are listed: the JSON API of the package index.
PYPI_URL = "https://pypi.org/pypi/harp-proxy/json"

#: Floor of the interval, so that the package index is never polled in a loop.
MIN_INTERVAL_SECONDS = 3600

_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION = re.compile(r"^(?P<count>\d+)(?P<unit>[smhd]?)$")


def parse_duration(value: str | int) -> int:
    """Seconds in a duration written as ``30s``, ``90m``, ``24h`` or ``1d`` (a bare number is seconds)."""
    match = _DURATION.match(str(value).strip())
    if not match:
        raise ValueError("Use a duration like 30s, 90m, 24h or 1d.")
    seconds = int(match["count"]) * _UNITS[match["unit"] or "s"]
    if seconds <= 0:
        raise ValueError("The duration must be positive.")
    return seconds


class UpdateCheckSettings(ApplicationSettingsMixin, Configurable):
    interval: str | int = Field("24h", description="Time between two checks, like 90m, 24h or 1d, at least 1h.")

    url: str = Field(PYPI_URL, description="JSON document listing the releases, in the format of the PyPI JSON API.")

    @field_validator("interval")
    @classmethod
    def _validate_interval(cls, value):
        if parse_duration(value) < MIN_INTERVAL_SECONDS:
            raise ValueError("The interval must be at least 1h.")
        return value

    @property
    def interval_seconds(self) -> int:
        return parse_duration(self.interval)
