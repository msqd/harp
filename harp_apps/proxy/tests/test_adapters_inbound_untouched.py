"""Building the upstream request never touches the inbound one: listeners running after the adapter (response filters,
rules, the transaction end) must see what the client sent, not what HARP sent upstream."""

import pytest
from httpx import AsyncClient

from harp.http import HttpRequest
from harp_apps.proxy.adapters import HttpClientProxyAdapter


async def _build():
    async with AsyncClient() as client:
        adapter = HttpClientProxyAdapter(client)
        request = HttpRequest(
            method="GET", path="/x", headers={"User-Agent": "x", "Host": "a.example"}, body=b"", client_ipaddr="1.2.3.4"
        )
        await request.aread()
        return request, adapter._build_request(request, "http://upstream.example:8080/x")


@pytest.mark.asyncio
async def test_inbound_headers_are_unchanged_after_building_the_upstream_request():
    request, _ = await _build()

    assert request.headers["user-agent"] == "x"
    assert request.headers["host"] == "a.example"


@pytest.mark.asyncio
async def test_upstream_still_receives_harp_user_agent_and_host():
    _, remote = await _build()

    assert remote.headers["user-agent"].startswith("harp")
    assert remote.headers["host"] == "upstream.example:8080"
    assert remote.headers["x-forwarded-for"] == "1.2.3.4"


@pytest.mark.asyncio
async def test_response_stage_listener_sees_the_client_user_agent():
    from httpx import MockTransport, Response

    from harp_apps.proxy.controllers import HttpProxyController
    from harp_apps.proxy.events import EVENT_FILTER_PROXY_RESPONSE
    from harp_apps.proxy.settings import Endpoint

    seen = {}

    class Dispatcher:
        async def adispatch(self, event_id, event=None):
            if event_id == EVENT_FILTER_PROXY_RESPONSE:
                seen["user-agent"] = event.request.headers["user-agent"]
            return event

    endpoint = Endpoint.from_kwargs(settings={"name": "test", "port": 80, "url": "http://example.com"})
    async with AsyncClient(transport=MockTransport(lambda r: Response(200, text="ok"))) as client:
        controller = HttpProxyController(
            http_client=client, remote=endpoint.remote, name="test", dispatcher=Dispatcher()
        )
        request = HttpRequest(method="GET", path="/x", headers={"User-Agent": "x"}, body=b"")
        await controller(request)

    assert seen["user-agent"] == "x"
