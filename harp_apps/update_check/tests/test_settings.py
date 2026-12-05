import pytest
from pydantic import ValidationError

from harp.config import ConfigurationBuilder
from harp.config.asdict import asdict
from harp_apps.update_check.settings import PYPI_URL, UpdateCheckSettings


def test_defaults():
    assert asdict(UpdateCheckSettings(), verbose=True) == {"enabled": True, "interval": "24h", "url": PYPI_URL}
    assert PYPI_URL == "https://pypi.org/pypi/harp-proxy/json"


@pytest.mark.parametrize(
    "value, seconds", [("24h", 86400), ("90m", 5400), ("1d", 86400), ("30s", 30), (3600, 3600), ("3600", 3600)]
)
def test_interval_is_a_duration(value, seconds):
    assert UpdateCheckSettings(interval=value).interval_seconds == seconds


@pytest.mark.parametrize("value", ["", "soon", "0h", "-1h", 0, -5, "1w"])
def test_invalid_interval_is_rejected(value):
    with pytest.raises(ValidationError):
        UpdateCheckSettings(interval=value)


def test_is_a_default_application():
    builder = ConfigurationBuilder(use_default_applications=True)
    builder.build()
    assert "update_check" in builder.applications


def test_disabled_application_is_not_loaded():
    builder = ConfigurationBuilder(use_default_applications=True)
    builder.add_values({"update_check": {"enabled": False}})
    builder.build()
    assert "update_check" not in builder.applications
