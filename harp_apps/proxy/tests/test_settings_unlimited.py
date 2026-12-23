"""``max_request_body_size`` accepts ``unlimited`` (and YAML ``null``), from every source (#2026)."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from harp.config import asdict
from harp.config.builders import ConfigurationBuilder
from harp_apps.proxy.settings import EndpointSettings, ProxySettings

MiB = 1024 * 1024
ENDPOINT = {"name": "a", "port": 4000, "url": "http://x"}
ENV_NAME = "HARP_PROXY__MAX_REQUEST_BODY_SIZE"


def build_proxy_settings(monkeypatch, *, env=None, options=None) -> ProxySettings:
    monkeypatch.delenv(ENV_NAME, raising=False)
    if env is not None:
        monkeypatch.setenv(ENV_NAME, env)
    cli = SimpleNamespace(
        applications=None,
        enable=(),
        disable=(),
        examples=(),
        files=(),
        options=options or {},
        endpoints={},
        strict=False,
    )
    return ConfigurationBuilder.from_commandline_options(cli).build()["proxy"]


# Proxy level, every source


def test_unlimited_removes_the_proxy_cap_from_yaml_like_values():
    assert ProxySettings(max_request_body_size="unlimited").max_request_body_size == "unlimited"


def test_yaml_null_removes_the_proxy_cap():
    assert ProxySettings(max_request_body_size=None).max_request_body_size is None


def test_unlimited_removes_the_proxy_cap_from_set(monkeypatch):
    settings = build_proxy_settings(monkeypatch, options={"proxy.max_request_body_size": "unlimited"})
    assert settings.max_request_body_size == "unlimited"


def test_unlimited_removes_the_proxy_cap_from_the_environment(monkeypatch):
    settings = build_proxy_settings(monkeypatch, env="unlimited")
    assert settings.max_request_body_size == "unlimited"


def test_the_default_cap_is_still_32mib(monkeypatch):
    assert build_proxy_settings(monkeypatch).max_request_body_size == 32 * MiB


@pytest.mark.parametrize("spelling", ["Unlimited", "UNLIMITED", " unlimited "])
def test_unlimited_is_case_insensitive(spelling):
    assert ProxySettings(max_request_body_size=spelling).max_request_body_size == "unlimited"
    assert EndpointSettings(**ENDPOINT, max_request_body_size=spelling).max_request_body_size == "unlimited"


@pytest.mark.parametrize("spelling", ["", "None", "null", "none", "no", "infinity", "-1", "0"])
def test_any_other_string_still_fails_with_the_current_message(spelling):
    # The strings "null", "None" and "" from an environment variable or --set are not YAML null: only `unlimited` is
    # the word for no cap, so there is one spelling.
    with pytest.raises(ValidationError, match="max_request_body_size"):
        ProxySettings(max_request_body_size=spelling)


def test_an_invalid_string_keeps_the_byte_size_message():
    with pytest.raises(ValidationError, match="could not parse value and unit from byte string"):
        ProxySettings(max_request_body_size="lots")


@pytest.mark.parametrize("spelling", ["null", "None", ""])
def test_null_strings_from_the_environment_are_refused(monkeypatch, spelling):
    with pytest.raises(ValidationError, match="max_request_body_size"):
        build_proxy_settings(monkeypatch, env=spelling)


@pytest.mark.parametrize("spelling", ["null", "None", ""])
def test_null_strings_from_set_are_refused(monkeypatch, spelling):
    with pytest.raises(ValidationError, match="max_request_body_size"):
        build_proxy_settings(monkeypatch, options={"proxy.max_request_body_size": spelling})


# Endpoint level


def test_unlimited_is_accepted_at_endpoint_level():
    assert EndpointSettings(**ENDPOINT, max_request_body_size="unlimited").max_request_body_size == "unlimited"


def test_an_endpoint_without_a_cap_inherits_the_proxy_one():
    assert EndpointSettings(**ENDPOINT).max_request_body_size is None


def test_an_endpoint_unlimited_is_accepted_from_set(monkeypatch):
    endpoints = [{**ENDPOINT, "max_request_body_size": "unlimited"}]
    settings = build_proxy_settings(monkeypatch, options={"proxy.endpoints": endpoints})
    assert settings.endpoints[0].max_request_body_size == "unlimited"


def test_an_invalid_endpoint_string_still_fails():
    with pytest.raises(ValidationError, match="max_request_body_size"):
        EndpointSettings(**ENDPOINT, max_request_body_size="null")


# Which cap an endpoint ends up with


def effective_cap(proxy_cap, endpoint_cap):
    proxy = ProxySettings(max_request_body_size=proxy_cap, request_body_budget="1GiB")
    return proxy.max_request_body_size_of(EndpointSettings(**ENDPOINT, max_request_body_size=endpoint_cap))


def test_an_endpoint_unlimited_overrides_a_proxy_cap():
    assert effective_cap("10MiB", "unlimited") is None


def test_an_endpoint_cap_overrides_a_proxy_unlimited():
    assert effective_cap("unlimited", "10MiB") == 10 * MiB


def test_an_endpoint_without_a_cap_takes_the_proxy_cap():
    assert effective_cap("10MiB", None) == 10 * MiB


def test_an_endpoint_without_a_cap_takes_a_proxy_unlimited():
    assert effective_cap("unlimited", None) is None


def test_an_endpoint_without_a_cap_takes_a_proxy_null():
    assert effective_cap(None, None) is None


# The budget


def test_the_budget_refuses_unlimited_with_a_message_saying_so():
    with pytest.raises(ValidationError, match="request_body_budget cannot be unlimited"):
        ProxySettings(request_body_budget="unlimited")


def test_the_budget_refuses_unlimited_whatever_the_case():
    with pytest.raises(ValidationError, match="request_body_budget cannot be unlimited"):
        ProxySettings(request_body_budget="UNLIMITED")


def test_the_budget_keeps_the_byte_size_message_for_other_strings():
    with pytest.raises(ValidationError, match="could not parse value and unit from byte string"):
        ProxySettings(request_body_budget="lots")


def test_unlimited_caps_are_bounded_by_the_budget_not_by_the_startup_check():
    # No crash whatever the budget: bodies above half of it are answered 413 at runtime.
    assert ProxySettings(max_request_body_size="unlimited", request_body_budget="1MiB")
    endpoint = {**ENDPOINT, "max_request_body_size": "unlimited"}
    assert ProxySettings(endpoints=[endpoint], request_body_budget="1MiB", max_request_body_size="256KiB")


# Serialisation


@pytest.mark.parametrize("cap", ["unlimited", None, "10MiB"])
def test_the_effective_proxy_settings_round_trip(cap):
    settings = ProxySettings(max_request_body_size=cap)
    assert ProxySettings(**asdict(settings, verbose=True)).max_request_body_size == settings.max_request_body_size


def test_the_effective_settings_show_unlimited():
    dumped = asdict(ProxySettings(max_request_body_size="unlimited"), verbose=True)
    assert dumped["max_request_body_size"] == "unlimited"


def test_the_effective_endpoint_settings_round_trip():
    settings = EndpointSettings(**ENDPOINT, max_request_body_size="unlimited")
    dumped = asdict(settings, verbose=True)
    assert dumped["max_request_body_size"] == "unlimited"
    assert EndpointSettings(**dumped).max_request_body_size == "unlimited"


# Wiring


async def test_the_controllers_get_the_effective_cap_of_their_endpoint():
    builder = ConfigurationBuilder({"applications": ["http_client", "proxy"]}, use_default_applications=False)
    builder.add_values(
        {
            "proxy": {
                "max_request_body_size": "10MiB",
                "endpoints": [
                    {"name": "a", "port": 4001, "url": "http://a", "max_request_body_size": "unlimited"},
                    {"name": "b", "port": 4002, "url": "http://b"},
                ],
            }
        }
    )
    system = await builder.abuild_system(validate_dependencies=False)
    try:
        assert system.provider.get("proxy.controllers.a_controller").max_request_body_size is None
        assert system.provider.get("proxy.controllers.b_controller").max_request_body_size == 10 * MiB
    finally:
        await system.dispose()
