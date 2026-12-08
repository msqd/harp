"""Environment variables that are not configuration must not become application keys."""

import logging
from types import SimpleNamespace

import pytest

from harp.config.builders import ConfigurationBuilder


@pytest.mark.parametrize("name, value", [("HARP_DISTRIBUTION", "docker"), ("HARP_NO_UPDATE_CHECK", "1")])
def test_strict_boot_ignores_non_configuration_variables(monkeypatch, caplog, name, value):
    monkeypatch.setenv(name, value)
    options = SimpleNamespace(
        applications=None, enable=(), disable=(), examples=(), files=(), options={}, endpoints={}, strict=True
    )

    builder = ConfigurationBuilder.from_commandline_options(options)
    with caplog.at_level(logging.WARNING):
        builder.build(strict=True)

    assert not [r for r in caplog.records if "not loaded" in r.getMessage()]
