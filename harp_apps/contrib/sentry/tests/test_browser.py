import pytest

from harp.config import ConfigurationBuilder
from harp_apps.contrib.sentry.browser import browser_dsn


def _config(dsn=None, *, loaded=True, **settings):
    applications = ["harp_apps.contrib.sentry"] if loaded else []
    if dsn is not None:
        settings["dsn"] = dsn
    return ConfigurationBuilder(
        {"applications": applications, "sentry": settings}, use_default_applications=False
    ).build()


@pytest.mark.parametrize(
    "dsn, value, origin",
    [
        ("https://key@sentry.example.com/1", "https://key@sentry.example.com/1", "https://sentry.example.com"),
        ("https://key:secret@sentry.example.com/1", "https://key@sentry.example.com/1", "https://sentry.example.com"),
        ("http://key@sentry:9000/1", "http://key@sentry:9000/1", "http://sentry:9000"),
        ("https://key@sentry.example.com:443/1", "https://key@sentry.example.com/1", "https://sentry.example.com"),
        ("http://key@10.0.0.1:80/1", "http://key@10.0.0.1/1", "http://10.0.0.1"),
        ("https://key@example.com/a/b/12", "https://key@example.com/a/b/12", "https://example.com"),
        ("https://key@Example.com/1?x=secret#secret", "https://key@example.com/1", "https://example.com"),
    ],
    ids=["plain", "legacy-secret", "port", "default-https-port", "default-http-port", "path-prefix", "query-dropped"],
)
def test_the_browser_gets_the_public_part_and_the_origin(dsn, value, origin):
    assert browser_dsn(_config(dsn)) == (value, origin)


@pytest.mark.parametrize(
    "dsn",
    [
        "https://key@sentry.example.com;script-src */1",
        "https://key@sentry.example.com */1",
        "https://key@*/1",
        "https://key@*.example.com/1",
        "https://key@sentry.example.com,evil.example.com/1",
        "https://key@[::1]/1",
        "https://key@[::1]:9000/1",
        "https://key@sentry_web/1",
        "https://key@séntry.example.com/1",
        "https://ke-y@sentry.example.com/1",
        "https://key@sentry.example.com/a b;/1",
    ],
)
def test_a_dsn_the_browser_or_its_policy_cannot_take_counts_as_none(dsn):
    assert browser_dsn(_config(dsn)) is None


@pytest.mark.parametrize("dsn", [None, ""], ids=["no-dsn", "empty-dsn"])
def test_without_a_dsn_there_is_none(dsn):
    assert browser_dsn(_config(dsn)) is None


DSN = "https://key@sentry.example.com/1"


def test_a_dsn_without_the_application_is_none():
    assert browser_dsn(_config(DSN, loaded=False)) is None


def test_a_disabled_application_has_none():
    assert browser_dsn(_config(DSN, enabled=False)) is None
