"""``proxy.client_write_timeout`` and ``proxy.min_response_body_rate`` bound the time a client may take to accept a
response, on every port the system serves."""

import pytest
from pydantic import ValidationError

from harp.config import ConfigurationBuilder
from harp.settings import DEFAULT_CLIENT_WRITE_TIMEOUT, DEFAULT_MIN_RESPONSE_BODY_RATE
from harp_apps.proxy.settings import ProxySettings


async def _kernel(values: dict):
    builder = ConfigurationBuilder(use_default_applications=False)
    builder.applications.add("proxy")
    builder.add_values({"proxy": values})
    system = await builder.abuild_system(validate_dependencies=False)
    kernel = system.asgi_app
    await system.dispose()
    return kernel


def test_defaults():
    settings = ProxySettings()

    assert settings.client_write_timeout == DEFAULT_CLIENT_WRITE_TIMEOUT == 30.0
    assert settings.min_response_body_rate == DEFAULT_MIN_RESPONSE_BODY_RATE == 1024


async def test_the_settings_reach_the_kernel():
    kernel = await _kernel({"client_write_timeout": 7.5, "min_response_body_rate": "2KiB"})

    assert (kernel.send_timeout, kernel.min_send_rate) == (7.5, 2048)


async def test_without_settings_the_kernel_keeps_the_defaults():
    kernel = await _kernel({})

    assert (kernel.send_timeout, kernel.min_send_rate) == (30.0, 1024)


async def test_a_zero_rate_reaches_the_kernel():
    kernel = await _kernel({"min_response_body_rate": 0})

    assert kernel.min_send_rate == 0


def test_a_zero_write_timeout_is_refused():
    with pytest.raises(ValidationError):
        ProxySettings(client_write_timeout=0)
