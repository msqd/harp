import asyncio

import httpx
import pytest
import respx
from httpx import ConnectTimeout

from harp.config.asdict import asdict
from harp.utils.testing.config import BaseConfigurableTest
from harp_apps.proxy.constants import CHECKING, DOWN, UP
from harp_apps.proxy.settings.remote import Remote, RemoteSettings


class TestRemoteSettings(BaseConfigurableTest):
    type = RemoteSettings
    expected_verbose = {
        "break_on": ["network_error", "unhandled_exception"],
        "check_after": 10.0,
        "endpoints": None,
        "min_pool_size": 1,
        "probe": None,
        "liveness": {"type": "inherit"},
    }

    def test_validate_break_on(self):
        obj = self.create(break_on={"http_5xx", "network_error"})
        assert asdict(obj) == {"break_on": ["http_5xx", "network_error"]}

    def test_validate_break_on_invalid(self):
        with pytest.raises(ValueError):
            self.create(break_on={"invalid_value"})

    def test_getitem(self):
        obj = self.create(endpoints=[{"url": "http://example.com"}])
        assert obj["http://example.com"] == obj.endpoints[0]
        assert obj["http://example.com/"] == obj.endpoints[0]
        with pytest.raises(KeyError):
            _ = obj["http://invalid.com"]

    def test_asdict(self):
        remote = self.create(endpoints=[{"url": "http://example.com"}])
        assert asdict(remote) == {"endpoints": [{"url": "http://example.com/"}]}

    def test_asdict_with_nondefault_poolsize_and_thresholds(self):
        data = {
            "endpoints": [
                {
                    "url": "http://example.com/",
                    "liveness": {
                        "type": "naive",
                        "success_threshold": 2,
                        "failure_threshold": 4,
                    },
                }
            ],
            "min_pool_size": 2,
        }
        remote = self.create(**data)
        assert asdict(remote) == data
        assert asdict(RemoteSettings(**asdict(remote))) == asdict(remote)


class TestRemoteStateful(BaseConfigurableTest):
    type = Remote
    initial = {"settings": TestRemoteSettings.initial}
    expected = {
        "current_pool": [],
        "endpoints": [],
        "settings": {
            "break_on": ["network_error", "unhandled_exception"],
            "check_after": 10.0,
            "min_pool_size": 1,
        },
    }

    expected_verbose = {
        "current_pool": [],
        "current_pool_name": "default",
        "endpoints": [],
        "probe": None,
        "settings": {
            "break_on": ["network_error", "unhandled_exception"],
            "check_after": 10.0,
            "min_pool_size": 1,
        },
    }

    def test_remote_round_robin(self):
        remote = self.create(
            settings={
                "endpoints": [
                    {"url": "http://api0.example.com/"},
                    {"url": "http://api1.example.com/"},
                ]
            }
        )

        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api1.example.com/"
        assert remote.get_url() == "http://api0.example.com/"

        remote.set_down("http://api1.example.com/")
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api0.example.com/"

        remote.set_up("http://api1.example.com/")
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api1.example.com/"

    def test_remote_fallback(self):
        remote = self.create(
            settings={
                "endpoints": [
                    {"url": "http://api0.example.com/"},
                    {"url": "http://api1.example.com/"},
                    {"url": "http://fallback.example.com/", "pools": ["fallback"]},
                ],
                "min_pool_size": 2,
            }
        )

        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api1.example.com/"
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api1.example.com/"

        remote.set_down("http://api1.example.com/")
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://fallback.example.com/"
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://fallback.example.com/"

        remote.set_up("http://api1.example.com/")
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api1.example.com/"
        assert remote.get_url() == "http://api0.example.com/"
        assert remote.get_url() == "http://api1.example.com/"

    def test_empty_pool(self):
        remote = self.create(settings={})
        with pytest.raises(IndexError):
            remote.get_url()

    def test_empty_pool_after_set_down(self):
        remote = self.create(settings={"endpoints": [{"url": "http://example.com"}]})
        assert remote.get_url() == "http://example.com/"
        remote.set_down("http://example.com")
        with pytest.raises(IndexError):
            remote.get_url()
        remote.set_up("http://example.com")
        assert remote.get_url() == "http://example.com/"

    async def test_repeated_set_down_schedules_one_return_to_checking(self):
        remote = self.create(settings={"endpoints": [{"url": "http://example.com"}], "check_after": 0.05})
        remote.set_down("http://example.com")
        remote.set_down("http://example.com")
        remote.set_up("http://example.com")
        remote.set_down("http://example.com")
        delayed = asyncio.all_tasks() - {asyncio.current_task()}

        await asyncio.sleep(0.2)

        assert [task.exception() for task in delayed if not task.cancelled()] == [None]
        assert remote["http://example.com"].status == CHECKING

    async def test_liveness_down_returns_to_checking_after_check_after(self):
        remote = Remote.from_settings_dict(
            {
                "endpoints": [{"url": "http://example.com"}],
                "liveness": {"type": "naive"},
                "break_on": ["http_5xx"],
                "check_after": 0.05,
            }
        )
        remote.notify_url_status("http://example.com", 500)
        assert remote["http://example.com"].status == DOWN

        await asyncio.sleep(0.2)

        assert remote["http://example.com"].status == CHECKING
        assert remote.get_url() == "http://example.com/"

    async def test_down_stays_down_until_check_after(self):
        remote = Remote.from_settings_dict(
            {
                "endpoints": [{"url": "http://example.com"}],
                "liveness": {"type": "naive"},
                "break_on": ["http_5xx"],
                "check_after": 10,
            }
        )
        remote.notify_url_status("http://example.com", 500)
        await asyncio.sleep(0.05)
        assert remote["http://example.com"].status == DOWN

    @pytest.mark.parametrize(
        "liveness", [{"type": "naive", "failure_threshold": 2}, {"type": "leaky", "threshold": 1.5}]
    )
    @pytest.mark.parametrize("returning", ["set_checking", "set_up"])
    def test_failure_score_resets_on_return(self, liveness, returning):
        remote = Remote.from_settings_dict({"endpoints": [{"url": "http://example.com"}], "liveness": liveness})
        endpoint = remote["http://example.com"]
        endpoint.failure("A")
        endpoint.failure("B")
        assert endpoint.status == DOWN

        getattr(remote, returning)("http://example.com")
        assert endpoint.status in (CHECKING, UP)

        endpoint.failure("C")
        assert endpoint.status != DOWN

    def test_success_resets_failure_score(self):
        remote = Remote.from_settings_dict(
            {
                "endpoints": [{"url": "http://example.com"}],
                "liveness": {"type": "naive", "failure_threshold": 2},
                "break_on": ["http_5xx"],
            }
        )
        endpoint = remote["http://example.com"]
        remote.notify_url_status("http://example.com", 500)
        remote.notify_url_status("http://example.com", 200)
        remote.notify_url_status("http://example.com", 500)
        assert endpoint.status != DOWN

    def test_checking_to_up_honours_success_threshold(self):
        remote = Remote.from_settings_dict(
            {
                "endpoints": [{"url": "http://example.com"}],
                "liveness": {"type": "naive", "success_threshold": 2},
            }
        )
        remote.notify_url_status("http://example.com", 200)
        assert remote["http://example.com"].status == CHECKING
        remote.notify_url_status("http://example.com", 200)
        assert remote["http://example.com"].status == UP

    def test_liveness_type_that_cannot_build_is_unsupported(self, monkeypatch):
        from harp_apps.proxy.settings.liveness import NaiveLivenessSettings

        monkeypatch.delattr(NaiveLivenessSettings, "build_impl")
        with pytest.raises(NotImplementedError, match="Unsupported liveness type: naive"):
            Remote.from_settings_dict({"endpoints": [{"url": "http://example.com"}], "liveness": {"type": "naive"}})
        with pytest.raises(NotImplementedError, match="Unsupported liveness type: naive"):
            Remote.from_settings_dict({"endpoints": [{"url": "http://example.com", "liveness": {"type": "naive"}}]})

    def test_liveness_attribute_error_is_reported_as_itself(self, monkeypatch):
        from harp_apps.proxy.settings.liveness import NaiveLivenessSettings

        def broken(self):
            raise AttributeError("my own bug")

        monkeypatch.setattr(NaiveLivenessSettings, "build_impl", broken)
        with pytest.raises(AttributeError, match="my own bug"):
            Remote.from_settings_dict({"endpoints": [{"url": "http://example.com"}], "liveness": {"type": "naive"}})
        with pytest.raises(AttributeError, match="my own bug"):
            Remote.from_settings_dict({"endpoints": [{"url": "http://example.com", "liveness": {"type": "naive"}}]})

    @pytest.mark.parametrize(
        "liveness", [{"type": "naive"}, {"type": "leaky", "threshold": 3, "rate": 100.0}], ids=["naive", "leaky"]
    )
    async def test_live_success_leaves_a_down_endpoint_down(self, liveness):
        """A response that was in flight when the endpoint went DOWN does not bring it back: check_after does."""
        remote = Remote.from_settings_dict(
            {"endpoints": [{"url": "http://example.com"}], "liveness": liveness, "break_on": ["http_5xx"]}
        )
        endpoint = remote["http://example.com"]
        remote.set_up("http://example.com")
        while endpoint.status != DOWN:
            remote.notify_url_status("http://example.com", 503)
        recovery = endpoint._delayed_set_checking

        await asyncio.sleep(0.02)
        remote.notify_url_status("http://example.com", 200)

        assert endpoint.status == DOWN
        assert remote.current_pool == []
        assert endpoint._delayed_set_checking is recovery
        assert not recovery.done()

    def test_recovery_is_scheduled_again_once_the_previous_task_is_gone(self):
        """A recovery task that ended without running (its event loop closed) does not block the next one."""
        remote = Remote.from_settings_dict(
            {"endpoints": [{"url": "http://example.com"}], "liveness": {"type": "naive"}, "check_after": 0.05}
        )

        async def go_down():
            remote.set_down("http://example.com")

        async def refresh_and_wait():
            remote.refresh()
            await asyncio.sleep(0.2)

        asyncio.run(go_down())
        asyncio.run(refresh_and_wait())

        assert remote["http://example.com"].status == CHECKING

    def test_leaky_success_and_failure_sequence(self):
        """Leaky: failures fill the bucket, a success under the threshold closes a half-open endpoint and empties it."""
        remote = Remote.from_settings_dict(
            {
                "endpoints": [{"url": "http://example.com"}],
                "liveness": {"type": "leaky", "threshold": 3, "rate": 0.0},
                "break_on": ["http_5xx"],
            }
        )
        endpoint = remote["http://example.com"]
        assert endpoint.status == CHECKING

        remote.notify_url_status("http://example.com", 503)
        remote.notify_url_status("http://example.com", 503)
        assert endpoint.status == CHECKING

        remote.notify_url_status("http://example.com", 200)
        assert endpoint.status == UP

        # the bucket was emptied on the return to UP: one failure does not trip it again
        remote.notify_url_status("http://example.com", 503)
        remote.notify_url_status("http://example.com", 503)
        assert endpoint.status == UP

        remote.notify_url_status("http://example.com", 503)
        assert endpoint.status == DOWN
        assert remote.current_pool == []

    @respx.mock
    async def test_basic_probe(self):
        remote = self.create(
            settings={
                "endpoints": [{"url": "https://example.com", "liveness": {"type": "naive", "failure_threshold": 3}}],
                "probe": {"method": "GET", "path": "/health"},
            }
        )
        healthcheck = respx.get("https://example.com/health")
        url = remote["https://example.com"]

        # initial status is "checking"
        assert url.status == 0

        # service up :)
        healthcheck.mock(return_value=httpx.Response(200))

        # first check is performed, then the status should be up, (success threshold is 1)
        await remote.check()
        assert url.status > 0

        # subsequent checks call the health endpoint, and keep the status up
        await remote.check()
        assert url.status > 0

        # service down :(
        healthcheck.mock(return_value=httpx.Response(418))

        # if the health endpoint returns a 4xx or 5xx status, we start counting failures
        await remote.check()
        assert url.status > 0
        await remote.check()
        assert url.status > 0
        await remote.check()
        assert url.status < 0

        # service up again (what a relief) :)
        healthcheck.mock(return_value=httpx.Response(200))
        await remote.check()
        assert url.status > 0

    @respx.mock
    async def test_probe_errors(self):
        remote = self.create(
            settings={
                "endpoints": [{"url": "https://example.com", "liveness": {"type": "naive", "failure_threshold": 3}}],
                "probe": {"method": "GET", "path": "/health"},
            }
        )

        healthcheck = respx.get("https://example.com/health")
        url = remote["https://example.com"]

        # initial status is "checking"
        assert url.status == 0

        # service in error ...
        healthcheck.mock(side_effect=TimeoutError)

        await remote.check()
        await remote.check()
        assert url.status == 0  # still checking, under failure threshold
        assert url.failure_reasons == {"PROBE_TIMEOUT_ERROR"}

        await remote.check()
        assert url.status < 0  # threshold reached
        assert url.failure_reasons == {"PROBE_TIMEOUT_ERROR"}

        healthcheck.mock(return_value=httpx.Response(200))
        await remote.check()
        assert url.status > 0
        assert url.failure_reasons is None

        healthcheck.mock(return_value=httpx.Response(418))
        await remote.check()
        await remote.check()
        assert url.status > 0  # still up, under threshold
        assert url.failure_reasons == {"PROBE_HTTP_418"}

        await remote.check()
        assert url.status < 0  # threshold reached
        assert url.failure_reasons == {"PROBE_HTTP_418"}

        healthcheck.mock(return_value=httpx.Response(200))
        await remote.check()
        assert url.status > 0
        assert url.failure_reasons is None

    @respx.mock
    async def test_probe_timeout(self):
        healthcheck = respx.get("https://example.com/health")
        healthcheck.mock(side_effect=ConnectTimeout)

        remote = self.create(
            settings={
                "endpoints": [{"url": "https://example.com", "liveness": {"type": "naive", "failure_threshold": 3}}],
                "probe": {"method": "GET", "path": "/health", "timeout": 0.1},
            }
        )

        url = remote["https://example.com"]

        await remote.check()
        assert url.status == 0
        assert url.failure_reasons == {"PROBE_CONNECT_TIMEOUT"}

    def test_model_validate_returns_the_remote(self):
        assert isinstance(Remote.model_validate(self.initial), Remote)
