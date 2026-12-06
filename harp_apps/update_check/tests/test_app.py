import asyncio

import pytest
import respx

from harp.config import ConfigurationBuilder
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.update_check.service import UpdateCheck
from harp_apps.update_check.settings import PYPI_URL

RELEASES = {"releases": {"0.13.0": [{"yanked": False}], "0.13.1": [{"yanked": False}]}}


@pytest.fixture
def pypi():
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(PYPI_URL).respond(json=RELEASES)


@pytest.fixture(autouse=True)
def release_version(monkeypatch):
    monkeypatch.setattr("harp_apps.update_check.service.__version__", "0.13.0")
    monkeypatch.delenv("HARP_NO_UPDATE_CHECK", raising=False)


async def build(**settings):
    builder = ConfigurationBuilder({"applications": ["update_check"], **settings}, use_default_applications=False)
    return await builder.abuild_system()


async def test_building_the_system_makes_no_request(pypi):
    system = await build()
    try:
        await asyncio.sleep(0.05)
        assert not pypi.called
        assert system.provider.get(UpdateCheck).checked_at is None
    finally:
        await system.dispose()


async def test_server_startup_starts_the_checks_in_background(pypi):
    system = await build()
    try:
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        for _ in range(100):
            if pypi.called:
                break
            await asyncio.sleep(0.01)
        assert pypi.called
        service = system.provider.get(UpdateCheck)
        for _ in range(100):
            if service.latest:
                break
            await asyncio.sleep(0.01)
        assert service.latest == "0.13.1"
    finally:
        await system.dispose()


async def test_startup_does_not_wait_for_the_check():
    release = asyncio.Event()

    async def slow(request):
        await release.wait()
        raise RuntimeError("never reached before the assertion")

    with respx.mock(assert_all_called=False) as mock:
        mock.get(PYPI_URL).mock(side_effect=slow)
        system = await build()
        try:
            client = ASGICommunicator(system.asgi_app)
            await asyncio.wait_for(client.asgi_lifespan_startup(), timeout=1)
        finally:
            await system.dispose()


async def test_disabled_by_environment_makes_no_request(pypi, monkeypatch):
    monkeypatch.setenv("HARP_NO_UPDATE_CHECK", "1")
    system = await build()
    try:
        await ASGICommunicator(system.asgi_app).asgi_lifespan_startup()
        await asyncio.sleep(0.05)
        assert not pypi.called
    finally:
        await system.dispose()
