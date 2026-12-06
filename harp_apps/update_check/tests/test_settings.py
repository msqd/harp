import pytest
from pydantic import ValidationError

from harp.config import ConfigurationBuilder
from harp.config.asdict import asdict
from harp_apps.update_check.settings import PYPI_URL, UpdateCheckSettings


def test_defaults():
    assert asdict(UpdateCheckSettings(), verbose=True) == {"enabled": True, "interval": "24h", "url": PYPI_URL}
    assert PYPI_URL == "https://pypi.org/pypi/harp-proxy/json"


@pytest.mark.parametrize(
    "value, seconds", [("24h", 86400), ("90m", 5400), ("1d", 86400), ("60m", 3600), (3600, 3600), ("3600", 3600)]
)
def test_interval_is_a_duration(value, seconds):
    assert UpdateCheckSettings(interval=value).interval_seconds == seconds


@pytest.mark.parametrize("value", ["", "soon", "0h", "-1h", 0, -5, "1w", "1s", "59m", 3599])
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


def test_interval_error_names_the_setting():
    with pytest.raises(ValidationError, match="interval"):
        UpdateCheckSettings(interval="30m")


def test_interval_of_one_hour_is_accepted():
    assert UpdateCheckSettings(interval="1h").interval_seconds == 3600


def test_interval_description_offers_no_refused_value():
    description = UpdateCheckSettings.model_fields["interval"].description
    assert "30m" not in description
    assert "1h" in description


def test_environment_variables_are_not_configuration():
    """Renaming one side only would bring back the --strict abort, as the variable would be read as an application."""
    from harp.config.builders.configuration import NOT_CONFIGURATION_VARIABLES
    from harp_apps.update_check.service import ENV_DISABLE, ENV_DISTRIBUTION

    for name in (ENV_DISABLE, ENV_DISTRIBUTION):
        assert name.removeprefix("HARP_").lower() in NOT_CONFIGURATION_VARIABLES
