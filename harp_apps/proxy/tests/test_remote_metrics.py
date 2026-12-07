"""Endpoint state is exposed as prometheus metrics (#1313)."""

import itertools

import pytest
from prometheus_client import REGISTRY, generate_latest

from harp_apps.proxy.settings.endpoint import Endpoint, EndpointSettings
from harp_apps.proxy.settings.remote import Remote, RemoteSettings

URL_A = "http://a.test/"
URL_B = "http://b.test/"

_names = itertools.count()


@pytest.fixture
def name():
    """The registry is global: every test gets its own endpoint name."""
    return f"metrics-ep-{next(_names)}"


def make_remote(name, **kwargs) -> Remote:
    kwargs.setdefault("endpoints", [{"url": URL_A}, {"url": URL_B, "pools": ["fallback"]}])
    return Remote(settings=RemoteSettings(**kwargs), name=name)


def up(name, url):
    return REGISTRY.get_sample_value("harp_proxy_endpoint_up", {"endpoint": name, "url": url})


def pool_size(name, pool):
    return REGISTRY.get_sample_value("harp_proxy_pool_size", {"endpoint": name, "pool": pool})


def changes(name, url, from_, to):
    return REGISTRY.get_sample_value(
        "harp_proxy_endpoint_state_changes_total", {"endpoint": name, "url": url, "from": from_, "to": to}
    )


def up_endpoints() -> set[str]:
    return {
        s.labels["endpoint"]
        for family in REGISTRY.collect()
        if family.name == "harp_proxy_endpoint_up"
        for s in family.samples
    }


def test_gauges_exist_as_soon_as_the_remote_does(name):
    make_remote(name)

    assert up(name, URL_A) == 0  # CHECKING is not UP
    assert up(name, URL_B) == 0
    assert pool_size(name, "default") == 1
    assert pool_size(name, "fallback") == 1


def test_set_up_then_down_moves_the_gauge_and_counts_transitions(name):
    remote = make_remote(name)

    remote.set_up(URL_A)
    assert up(name, URL_A) == 1
    assert changes(name, URL_A, "CHECKING", "UP") == 1

    remote.set_down(URL_A)
    assert up(name, URL_A) == 0
    assert changes(name, URL_A, "UP", "DOWN") == 1
    assert pool_size(name, "default") == 0
    assert pool_size(name, "fallback") == 1

    remote.set_checking(URL_A)
    assert changes(name, URL_A, "DOWN", "CHECKING") == 1
    assert pool_size(name, "default") == 1


def test_setting_the_state_it_already_has_counts_nothing(name):
    remote = make_remote(name)
    remote.set_up(URL_A)
    remote.set_up(URL_A)

    assert changes(name, URL_A, "CHECKING", "UP") == 1
    assert changes(name, URL_A, "UP", "UP") is None


def test_liveness_failure_takes_the_gauge_down(name):
    remote = make_remote(name, liveness={"type": "naive", "failure_threshold": 1}, break_on=["http_5xx"])
    remote.set_up(URL_A)

    remote.notify_url_status(URL_A, 503)

    assert up(name, URL_A) == 0
    assert changes(name, URL_A, "UP", "DOWN") == 1


def test_liveness_success_brings_the_gauge_up(name):
    remote = make_remote(name, liveness={"type": "naive", "success_threshold": 1})

    remote.notify_url_status(URL_A, 200)

    assert up(name, URL_A) == 1
    assert changes(name, URL_A, "CHECKING", "UP") == 1


def test_a_url_is_a_separate_series_per_endpoint(name):
    other = f"{name}-other"
    make_remote(name).set_up(URL_A)
    make_remote(other)

    assert up(name, URL_A) == 1
    assert up(other, URL_A) == 0


def test_no_series_for_an_endpoint_or_url_that_is_not_configured(name):
    remote = make_remote(name)

    with pytest.raises(KeyError):
        remote.set_up("http://unknown.test/")

    assert up(name, "http://unknown.test/") is None
    assert up("not-configured", URL_A) is None
    assert pool_size("not-configured", "default") is None


def test_endpoint_names_its_remote(name):
    Endpoint(settings=EndpointSettings(name=name, remote={"endpoints": [{"url": URL_A}]}))

    assert up(name, URL_A) == 0


def test_a_remote_without_a_name_exposes_nothing():
    before = up_endpoints()

    Remote(settings=RemoteSettings(endpoints=[{"url": "http://anon.test/"}]))

    assert up_endpoints() == before


def test_url_labels_never_carry_credentials(name):
    remote = make_remote(name, endpoints=[{"url": "http://user:s3cret@c.test/"}])

    remote.set_up("http://user:s3cret@c.test/")
    remote.set_down("http://user:s3cret@c.test/")

    scraped = generate_latest().decode()
    assert "s3cret" not in scraped
    assert "user:" not in scraped
    assert "@c.test" not in scraped
    assert up(name, "http://c.test/") == 0
    assert changes(name, "http://c.test/", "UP", "DOWN") == 1


@pytest.mark.parametrize(
    "configured, label",
    [
        ("http://c.test/x?api_key=SECRET", "http://c.test/x"),
        ("http://c.test/x#access_token=S", "http://c.test/x"),
        ("http://user:pw@c.test:8080/x?a=SECRET#frag", "http://c.test:8080/x"),
        ("http://[::1]:8080/x?a=SECRET", "http://[::1]:8080/x"),
    ],
)
def test_url_labels_keep_scheme_host_port_and_path_only(name, configured, label):
    remote = make_remote(name, endpoints=[{"url": configured}])

    remote.set_up(configured)

    assert up(name, label) == 1
    scraped = generate_latest().decode()
    for secret in ("SECRET", "access_token", "frag", "pw@"):
        assert secret not in scraped


def test_urls_with_the_same_label_get_a_position_suffix(name, caplog):
    first, second = "http://u1:SECRET1@c.test/", "http://u2:SECRET2@c.test/"

    remote = make_remote(name, endpoints=[{"url": first}, {"url": second}, {"url": URL_B}])
    remote.set_up(second)

    assert up(name, "http://c.test/ (1)") == 0
    assert up(name, "http://c.test/ (2)") == 1
    assert up(name, URL_B) == 0
    assert changes(name, "http://c.test/ (2)", "CHECKING", "UP") == 1
    assert changes(name, "http://c.test/ (1)", "CHECKING", "UP") is None
    warnings = [
        r.msg for r in caplog.records if r.levelname == "WARNING" and r.name == "harp_apps.proxy.settings.remote"
    ]
    assert len(warnings) == 1
    assert warnings[0]["endpoint"] == name
    assert warnings[0]["urls"] == 2
    assert warnings[0]["label"] == "http://c.test/"
    assert "SECRET" not in str(warnings[0])


def test_urls_with_distinct_labels_keep_independent_transitions(name):
    remote = make_remote(name, endpoints=[{"url": "http://c.test/a?k=1"}, {"url": "http://c.test/b?k=1"}])

    remote.set_up("http://c.test/a?k=1")

    assert changes(name, "http://c.test/a", "CHECKING", "UP") == 1
    assert changes(name, "http://c.test/b", "CHECKING", "UP") is None


def test_exposition_carries_created_for_the_down_counter(name):
    """The flapping alert rule counts the first DOWNs of a new url through ``_created`` (#1801)."""
    make_remote(name).set_down(URL_A)

    exposed = generate_latest(REGISTRY).decode().splitlines()

    assert any(
        line.startswith("harp_proxy_endpoint_state_changes_created{")
        and f'endpoint="{name}"' in line
        and 'to="DOWN"' in line
        for line in exposed
    )
