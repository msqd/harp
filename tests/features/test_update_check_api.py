"""``GET /api/system`` reports what the update check found, and works whether or not the application is loaded."""

import asyncio

import orjson
import pytest
import respx

from harp.config import ConfigurationBuilder
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.dashboard.controllers import DashboardController
from harp_apps.update_check.settings import PYPI_URL

DASHBOARD_PORT = 4080

RELEASES = {
    "releases": {
        "0.13.0": [{"yanked": False}],
        "0.13.2": [{"yanked": False}],
        "0.14.0": [{"yanked": False}],
    }
}


@pytest.fixture(autouse=True)
def static_assets(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>dashboard</html>")
    monkeypatch.setattr(DashboardController, "static_build_path", str(tmp_path))
    monkeypatch.setattr("harp_apps.update_check.service.__version__", "0.13.0")
    monkeypatch.delenv("HARP_NO_UPDATE_CHECK", raising=False)


@pytest.fixture
async def boot(test_api):
    systems = []

    async def _boot(*applications):
        builder = ConfigurationBuilder(use_default_applications=False)
        for app in ("http_client", "proxy", "storage", "dashboard", *applications):
            builder.applications.add(app)
        builder.add_values(
            {
                "storage": {"url": "sqlite:///:memory:", "migrate": True},
                "dashboard": {"devserver": {"enabled": False}, "auth": {"type": "none"}},
                "proxy": {"endpoints": [{"port": 80, "name": "test", "url": test_api.url}]},
            }
        )
        system = await builder.abuild_system(validate_dependencies=False)
        systems.append(system)
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        return client

    yield _boot

    for system in systems:
        await system.dispose()


async def get_update(client) -> dict:
    response = await client.http_request("GET", "/api/system/", port=DASHBOARD_PORT)
    assert response["status"] == 200
    return orjson.loads(response["body"])["update"]


async def test_update_is_reported_when_the_application_is_absent(boot):
    client = await boot()

    update = await get_update(client)

    assert update["enabled"] is False
    assert update["latest"] is None and update["latest_patch"] is None and update["checked_at"] is None


async def test_update_before_the_first_check_finished(boot):
    with respx.mock(assert_all_called=False) as mock:
        gate = asyncio.Event()

        async def slow(request):
            await gate.wait()

        mock.get(PYPI_URL).mock(side_effect=slow)
        client = await boot("update_check")

        update = await get_update(client)

    assert update == {"enabled": True, "current": "0.13.0", "latest": None, "latest_patch": None, "checked_at": None}


async def test_update_after_a_check(boot):
    with respx.mock(assert_all_called=False) as mock:
        mock.get(PYPI_URL).respond(json=RELEASES)
        client = await boot("update_check")
        for _ in range(200):
            update = await get_update(client)
            if update["checked_at"]:
                break
            await asyncio.sleep(0.01)

    assert update["enabled"] is True
    assert update["current"] == "0.13.0"
    assert update["latest_patch"] == "0.13.2"
    assert update["latest"] == "0.14.0"
    assert update["checked_at"]
