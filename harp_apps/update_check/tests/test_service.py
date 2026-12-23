import asyncio
import gzip
import logging
from datetime import UTC, datetime

import httpx
import pytest
import respx

from harp_apps.update_check.service import LOGGER_NAME as LOGGER, UpdateCheck
from harp_apps.update_check.settings import PYPI_URL, UpdateCheckSettings


def pypi(*versions: str, yanked: tuple[str, ...] = (), empty: tuple[str, ...] = ()) -> dict:
    releases = {v: [{"yanked": v in yanked}] for v in versions}
    releases.update({v: [] for v in empty})
    return {"info": {"name": "harp-proxy"}, "releases": releases}


RELEASES = pypi("0.12.0", "0.13.0", "0.13.1", "0.13.2", "0.14.0", "0.14.1rc1", "0.15.0.dev1", "0.14.0.post1")


def make(current="0.13.0", *, environ=None, **settings) -> UpdateCheck:
    return UpdateCheck(UpdateCheckSettings(**settings), current=current, environ=environ or {})


def infos(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]


@pytest.fixture
def pypi_mock():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(PYPI_URL)


async def test_reports_patch_and_latest(pypi_mock):
    pypi_mock.respond(json=RELEASES)
    check = make("0.13.0")

    await check.check()

    assert check.latest_patch == "0.13.2"
    assert check.latest == "0.14.0.post1"
    assert isinstance(check.checked_at, datetime) and check.checked_at.tzinfo == UTC


async def test_only_what_is_newer(pypi_mock):
    pypi_mock.respond(json=RELEASES)
    check = make("0.14.0.post1")

    await check.check()

    assert (check.latest_patch, check.latest) == (None, None)
    assert check.checked_at is not None


async def test_patch_may_be_the_latest(pypi_mock):
    pypi_mock.respond(json=pypi("0.13.0", "0.13.1"))
    check = make("0.13.0")

    await check.check()

    assert (check.latest_patch, check.latest) == ("0.13.1", "0.13.1")


async def test_yanked_prereleases_and_malformed_are_ignored(pypi_mock):
    pypi_mock.respond(
        json=pypi(
            "0.13.0",
            "0.13.1",
            "0.13.2",
            "0.13.3rc1",
            "0.13.4.dev0",
            "0.13.5+local",
            "not-a-version",
            yanked=("0.13.2",),
            empty=("0.13.9",),
        )
    )
    check = make("0.13.0")

    await check.check()

    assert (check.latest_patch, check.latest) == ("0.13.1", "0.13.1")


@pytest.mark.parametrize(
    "current", ["0.13.0rc1", "0.13.0.dev2", "0.13.0+local", "0.13.0-3-gabc1234-dirty", "unknown", "abc1234"]
)
async def test_non_release_builds_never_check(pypi_mock, current):
    check = make(current)

    await check.check()

    assert not check.enabled
    assert not pypi_mock.called


async def test_disabled_by_environment_makes_no_request(pypi_mock):
    check = make(environ={"HARP_NO_UPDATE_CHECK": "1"})

    await check.check()

    assert not check.enabled
    assert not pypi_mock.called


@pytest.mark.parametrize("value", ["", "0", "false"])
async def test_environment_not_set_to_true_does_not_disable(pypi_mock, value):
    pypi_mock.respond(json=RELEASES)
    check = make(environ={"HARP_NO_UPDATE_CHECK": value})

    await check.check()

    assert check.enabled and pypi_mock.called


async def test_disabled_by_setting_makes_no_request(pypi_mock):
    check = make(enabled=False)

    await check.check()

    assert not check.enabled
    assert not pypi_mock.called


async def test_request_is_anonymous(pypi_mock):
    pypi_mock.respond(json=RELEASES)

    await make().check()

    request = pypi_mock.calls.last.request
    assert request.headers["user-agent"] == "harp-update-check"
    assert request.headers["accept-encoding"] == "identity"
    assert request.content == b""
    assert request.method == "GET"
    assert request.url.query == b""
    assert not {"cookie", "authorization", "referer", "x-forwarded-for"} & set(request.headers)


async def test_uses_configured_url():
    with respx.mock as mock:
        route = mock.get("https://mirror.example.com/harp/json").respond(json=RELEASES)
        await make(url="https://mirror.example.com/harp/json").check()
    assert route.called


async def test_client_has_three_seconds_timeout_and_honours_proxy_environment(monkeypatch):
    seen = {}
    real = httpx.AsyncClient

    def spy(*args, **kwargs):
        seen.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr("harp_apps.update_check.service.httpx.AsyncClient", spy)
    with respx.mock as mock:
        mock.get(PYPI_URL).respond(json=RELEASES)
        await make().check()

    assert seen["timeout"] == 3.0
    assert seen.get("trust_env", True) is True


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=["a", "list"]),
        httpx.Response(200, json={"releases": "nope"}),
        httpx.Response(500),
        httpx.Response(200, content=b"x" * (1024 * 1024 + 1)),
        httpx.Response(200, content=gzip.compress(b'{"releases": {}}'), headers={"Content-Encoding": "gzip"}),
        httpx.ConnectError("offline"),
        httpx.ReadTimeout("slow"),
    ],
    ids=["invalid-json", "not-an-object", "bad-releases", "http-500", "over-1MiB", "gzip-anyway", "offline", "timeout"],
)
async def test_failures_keep_last_result_log_debug_and_stay_silent(pypi_mock, caplog, failure):
    check = make("0.13.0")
    pypi_mock.respond(json=pypi("0.13.0", "0.13.1"))
    await check.check()
    first = (check.latest_patch, check.latest, check.checked_at)
    caplog.clear()

    pypi_mock.mock(side_effect=lambda request: failure) if isinstance(failure, httpx.Response) else pypi_mock.mock(
        side_effect=failure
    )
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        await check.check()

    assert (check.latest_patch, check.latest, check.checked_at) == first
    assert not [r for r in caplog.records if r.levelno > logging.DEBUG]
    assert [r for r in caplog.records if r.levelno == logging.DEBUG and "update" in r.getMessage().lower()]


async def test_body_over_limit_is_cut_while_streaming(pypi_mock):
    chunks = 0

    async def body():
        nonlocal chunks
        for _ in range(1000):
            chunks += 1
            yield b"x" * 65536

    pypi_mock.mock(return_value=httpx.Response(200, content=body()))
    check = make()

    await check.check()

    assert check.latest is None and check.checked_at is None
    assert chunks < 40


async def test_one_info_line_per_newly_seen_version(pypi_mock, caplog):
    pypi_mock.respond(json=RELEASES)
    check = make("0.13.0")

    with caplog.at_level(logging.INFO, logger=LOGGER):
        await check.check()
        await check.check()

    messages = infos(caplog)
    assert len(messages) == 2
    assert any("0.13.2" in m for m in messages) and any("0.14.0.post1" in m for m in messages)
    assert all("pip install -U harp-proxy" in m and "/changelogs/" in m for m in messages)

    pypi_mock.respond(json=pypi("0.13.0", "0.13.2", "0.14.0.post1", "0.14.0.post2"))
    caplog.clear()
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await check.check()
    messages = infos(caplog)
    assert len(messages) == 1 and "0.14.0.post2" in messages[0]


async def test_version_that_is_both_patch_and_latest_is_announced_once(pypi_mock, caplog):
    pypi_mock.respond(json=pypi("0.13.0", "0.13.1"))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await make().check()
    assert len(infos(caplog)) == 1


async def test_docker_install_hint(pypi_mock, caplog):
    pypi_mock.respond(json=pypi("0.13.0", "0.13.1"))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        await make(environ={"HARP_DISTRIBUTION": "docker"}).check()
    (message,) = infos(caplog)
    assert "makersquad/harp-proxy:0.13.1" in message
    assert "pip install" not in message


def gauge(kind, version):
    from prometheus_client import REGISTRY

    return REGISTRY.get_sample_value("harp_update_available", {"kind": kind, "version": version})


async def test_gauge_exposes_available_versions(pypi_mock):
    pypi_mock.respond(json=RELEASES)

    await make("0.13.0").check()

    assert gauge("patch", "0.13.2") == 1
    assert gauge("latest", "0.14.0.post1") == 1


async def test_gauge_forgets_versions_no_longer_reported(pypi_mock):
    pypi_mock.respond(json=pypi("0.13.0", "0.13.1"))
    check = make("0.13.0")
    await check.check()
    pypi_mock.respond(json=pypi("0.13.0", "0.13.2"))

    await check.check()

    assert gauge("patch", "0.13.1") is None
    assert gauge("patch", "0.13.2") == 1


def test_as_dict_before_any_check():
    assert make("0.13.0").as_dict() == {
        "enabled": True,
        "current": "0.13.0",
        "latest": None,
        "latest_patch": None,
        "checked_at": None,
    }


def test_as_dict_when_disabled():
    assert make("0.13.0", enabled=False).as_dict()["enabled"] is False


async def test_as_dict_after_check(pypi_mock):
    pypi_mock.respond(json=RELEASES)
    check = make("0.13.0")
    await check.check()
    data = check.as_dict()
    assert data["latest"] == "0.14.0.post1" and data["latest_patch"] == "0.13.2"
    assert datetime.fromisoformat(data["checked_at"]).tzinfo is not None


async def test_run_checks_then_waits_for_the_interval(pypi_mock, monkeypatch):
    pypi_mock.respond(json=RELEASES)
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr("harp_apps.update_check.service.asyncio.sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        await make(interval="1h").run()

    assert sleeps == [3600, 3600]
    assert len(pypi_mock.calls) == 2


async def test_run_does_nothing_when_disabled(pypi_mock):
    await make(enabled=False).run()
    assert not pypi_mock.called


def test_official_image_declares_its_distribution():
    import harp

    with open(f"{harp.ROOT_DIR}/Dockerfile") as f:
        assert "ENV HARP_DISTRIBUTION=docker" in f.read().splitlines()


async def test_whole_fetch_is_bounded_and_keeps_last_result(pypi_mock, monkeypatch):
    check = make("0.13.0")
    pypi_mock.respond(json=pypi("0.13.0", "0.13.1"))
    await check.check()
    first = (check.latest_patch, check.latest, check.checked_at)
    monkeypatch.setattr("harp_apps.update_check.service.OVERALL_TIMEOUT", 0.2)

    async def trickle():
        for _ in range(100):
            await asyncio.sleep(0.1)
            yield b" "

    pypi_mock.respond(content=trickle())
    started = asyncio.get_running_loop().time()
    await check.check()

    assert asyncio.get_running_loop().time() - started < 1
    assert (check.latest_patch, check.latest, check.checked_at) == first


def test_whole_fetch_is_bounded_to_three_seconds():
    from harp_apps.update_check.service import OVERALL_TIMEOUT

    assert OVERALL_TIMEOUT == 3.0


async def test_failure_log_names_the_error_never_the_body(pypi_mock, caplog):
    secret = b'{"x": "\xff' + b"SECRET-BODY" * 500
    pypi_mock.respond(content=secret)

    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        await make().check()

    (record,) = [r for r in caplog.records if r.name == LOGGER and r.levelno == logging.DEBUG]
    message = record.getMessage()
    assert "UnicodeDecodeError" in message
    assert "SECRET-BODY" not in message
    assert len(message.encode()) < 1024


async def test_failure_log_names_the_error_type_and_message(pypi_mock, caplog):
    pypi_mock.respond(text="not json")

    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        await make().check()

    messages = [r.getMessage() for r in caplog.records if r.name == LOGGER]
    assert any("JSONDecodeError" in m and "Expecting value" in m for m in messages)


async def test_failure_log_escapes_control_characters_and_stays_short(pypi_mock, caplog):
    pypi_mock.mock(side_effect=httpx.ConnectError("boom\x1b[31m\nforged line " + "x" * 5000))

    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        await make().check()

    (record,) = [r for r in caplog.records if r.name == LOGGER and r.levelno == logging.DEBUG]
    # structlog hands the event over in a dict whose repr would hide raw characters: read the event itself.
    message = record.msg["event"] if isinstance(record.msg, dict) else record.getMessage()
    assert "ConnectError" in message
    assert "\x1b" not in message and "\n" not in message
    assert len(message.encode()) < 1024
