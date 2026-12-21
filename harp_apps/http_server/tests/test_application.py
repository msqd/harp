"""The http_server application is loaded by default and carries the server limits (#2025)."""

from types import SimpleNamespace

import pytest

from harp.commandline.options.server import CommonServerOptions
from harp.config import ConfigurationBuilder
from harp.config.adapters.hypercorn import HypercornAdapter
from harp_apps.http_server.settings import HttpServerSettings


def build(tmp_path, **options):
    path = tmp_path / "harp.yml"
    path.write_text("proxy:\n  endpoints: []\n")
    return ConfigurationBuilder.from_commandline_options(CommonServerOptions(files=(str(path),), **options)).build()


def hypercorn_config(settings):
    return HypercornAdapter(system=SimpleNamespace(config=settings))._create_hypercorn_config([])


def test_it_is_loaded_by_default_with_the_defaults(tmp_path):
    settings = build(tmp_path)

    assert settings["http_server"] == HttpServerSettings()
    assert settings["http_server"].http2_max_concurrent_streams == 32
    assert settings["http_server"].backlog == 100


def test_disabled_the_server_falls_back_to_the_defaults(tmp_path):
    settings = build(tmp_path, disable=("http_server",))

    assert "http_server" not in settings
    config = hypercorn_config(settings)
    assert (config.h2_max_concurrent_streams, config.backlog) == (32, 100)


def test_set_reaches_hypercorn(tmp_path):
    config = hypercorn_config(build(tmp_path, options=(("http_server.backlog", "7"),)))

    assert config.backlog == 7


def test_the_environment_reaches_hypercorn(tmp_path, monkeypatch):
    monkeypatch.setenv("HARP_HTTP_SERVER__BACKLOG", "9")
    monkeypatch.setenv("HARP_HTTP_SERVER__HTTP2_MAX_CONCURRENT_STREAMS", "4")

    config = hypercorn_config(build(tmp_path))

    assert (config.h2_max_concurrent_streams, config.backlog) == (4, 9)


@pytest.mark.parametrize("key", ["proxy.backlog", "proxy.http2_max_concurrent_streams"])
def test_the_old_proxy_keys_are_refused_like_any_unknown_proxy_key(tmp_path, key):
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        build(tmp_path, options=((key, "7"),))
