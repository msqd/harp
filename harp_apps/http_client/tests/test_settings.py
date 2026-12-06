import asyncio

import httpx
import pytest
from httpx import AsyncClient
from structlog.testing import capture_logs

from harp.config import ConfigurationBuilder
from harp.utils.testing.config import BaseConfigurableTest
from harp_apps.http_client.aiohttp_transport import AiohttpTransport
from harp_apps.http_client.settings import HttpClientSettings
from harp_apps.http_client.transports import AsyncFilterableTransport


class BaseHttpClientSettingsTest(BaseConfigurableTest):
    type = HttpClientSettings

    async def create_system(self, settings: HttpClientSettings, /):
        builder = ConfigurationBuilder(
            {
                "applications": ["http_client"],
                "http_client": settings,
            },
            use_default_applications=False,
        )

        return await builder.abuild_system(validate_dependencies=False)


class TestHttpClientSettings(BaseHttpClientSettingsTest):
    expected_verbose = {
        "enabled": True,
        "proxy_transport": {"type": "harp_apps.http_client.transports.AsyncFilterableTransport"},
        "timeout": 30.0,
        "transport": {
            "retries": 0,
            "type": "harp_apps.http_client.aiohttp_transport.AiohttpTransport",
            "verify": True,
        },
        "type": "httpx.AsyncClient",
    }

    async def test_default_settings(self):
        """Test http_client with default settings (no cache)."""
        settings = self.create()

        system = await self.create_system(settings)

        http_client = system.provider.get("http_client")
        assert http_client is system.provider.get(AsyncClient)
        assert isinstance(http_client._transport, AsyncFilterableTransport)
        assert isinstance(http_client._transport._transport, AiohttpTransport)

    async def test_partial_transport_block_keeps_the_default_type(self):
        settings = self.create(transport={"arguments": {"verify": True}})

        system = await self.create_system(settings)
        http_client = system.provider.get("http_client")

        assert isinstance(http_client._transport._transport, AiohttpTransport)

    async def test_httpx_transport_stays_selectable(self):
        settings = self.create(transport={"type": "httpx.AsyncHTTPTransport", "arguments": {"verify": True}})

        system = await self.create_system(settings)
        http_client = system.provider.get("http_client")

        assert isinstance(http_client._transport._transport, httpx.AsyncHTTPTransport)

    async def test_refused_transport_arguments_fail_naming_the_way_out(self):
        settings = self.create(transport={"arguments": {"verify": True, "retries": 2}})

        system = await self.create_system(settings)

        with pytest.raises(ValueError, match=r"httpx\.AsyncHTTPTransport"):
            system.provider.get("http_client")

    async def test_startup_log_names_the_event_loop_and_the_transport(self):
        loop_type = type(asyncio.get_running_loop())

        with capture_logs() as logs:
            await self.create_system(self.create())

        events = [log["event"] for log in logs if "upstream transport" in log["event"]]
        assert len(events) == 1
        assert f"{loop_type.__module__}.{loop_type.__qualname__}" in events[0]
        assert "harp_apps.http_client.aiohttp_transport.AiohttpTransport" in events[0]

    async def test_the_client_is_closed_when_the_system_is_disposed(self):
        system = await self.create_system(self.create())
        http_client = system.provider.get("http_client")

        await system.dispose()

        assert http_client.is_closed

    async def test_with_custom_transport(self):
        """Test http_client with custom transport."""
        settings = self.create(
            transport={"type": "httpx._client.BaseClient", "arguments": {}},
        )

        system = await self.create_system(settings)
        http_client = system.provider.get("http_client")

        assert isinstance(http_client._transport._transport, httpx._client.BaseClient)
