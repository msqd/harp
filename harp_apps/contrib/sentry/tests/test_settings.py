import importlib.util

import pytest
from pydantic import ValidationError

from harp_apps.contrib.sentry.settings import SentrySettings

DSN = "https://fakekey@sentry.example.com/1"


@pytest.fixture
def without_sentry_sdk(monkeypatch):
    find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util, "find_spec", lambda name, *args: None if name == "sentry_sdk" else find_spec(name, *args)
    )


def test_a_dsn_without_the_sdk_names_the_extra_to_install(without_sentry_sdk):
    with pytest.raises(ValidationError) as error:
        SentrySettings(dsn=DSN)

    assert error.value.error_count() == 1
    assert "pip install harp-proxy[sentry]" in str(error.value)
    assert "fakekey" not in str(error.value)


@pytest.mark.parametrize("dsn", [None, ""], ids=["no-dsn", "empty-dsn"])
def test_the_sdk_is_not_needed_without_a_dsn(without_sentry_sdk, dsn):
    assert not SentrySettings(dsn=dsn).dsn


@pytest.mark.parametrize(
    "dsn",
    [
        "fakekey",
        "fakekey:fakesecret@sentry.example.com/1",
        "https://sentry.example.com/1",
        "https://fakekey@sentry.example.com/not-a-project",
        "https://sentry.example.com:fakekey/1",
    ],
    ids=["not-a-url", "no-scheme", "no-key", "no-project", "bad-port"],
)
def test_a_malformed_dsn_is_refused_without_being_quoted(dsn):
    with pytest.raises(ValidationError) as error:
        SentrySettings(dsn=dsn)

    assert "sentry.dsn is not a valid DSN" in str(error.value)
    assert "fake" not in str(error.value)
