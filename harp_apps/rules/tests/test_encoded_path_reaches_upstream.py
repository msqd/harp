"""A deny rule on a path cannot be bypassed by an encoded spelling of it: under the default (aiohttp) transport, the
upstream receives the request line as the client sent it, never a decoded one the rule did not see (#1874)."""

import pytest
import pytest_asyncio

from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.http_client.tests.raw_server import RawServer
from harp_apps.storage.types import IStorage
from harp_apps.storage.worker import StorageAsyncWorkerQueue

from ._base import BaseRulesFlowTest

DENY = "from harp.http import HttpResponse\nresponse = HttpResponse('denied', status=403)"


class TestEncodedPathReachesUpstream(BaseRulesFlowTest):
    applications = ["http_client", "proxy", "rules", "storage"]

    @pytest_asyncio.fixture(autouse=True)
    async def _dispose_system(self):
        self.system = None
        yield
        if self.system:
            await self.system.dispose()

    async def get(self, server, rule, path):
        system = await self.create_system(
            {
                "proxy": {"endpoints": [{"name": "up", "port": 80, "url": server.url}]},
                "rules": {"*": {rule: {"on_request": DENY}}},
            },
            mock=lambda ctx: None,
        )
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        response = await client.http_get(path)
        await system.provider.get(StorageAsyncWorkerQueue).wait_until_empty()
        self.system = system
        return response

    @pytest.mark.parametrize(
        "rule, path",
        [("GET /admin", "/admin%3Bx=1"), ("GET /admin/*", "/admin%3B/users")],
    )
    async def test_encoded_path_is_not_decoded_on_its_way_to_the_upstream(self, rule, path):
        async with RawServer() as server:
            await self.get(server, rule, path)

        assert [r.split(b"\r\n")[0] for r in server.requests] == [f"GET {path} HTTP/1.1".encode()]

    async def test_stored_forwarded_request_records_the_url_as_sent(self):
        """What is stored for the forwarded request, not what goes on the wire (the test above checks that)."""
        async with RawServer() as server:
            await self.get(server, "GET /admin", "/admin%3Bx=1")
        storage = self.system.provider.get(IStorage)
        transactions = await storage.get_transaction_list(username="anonymous", with_messages=True)
        forwarded = next(m for m in transactions[0].messages if m.kind == "forwarded-request")
        assert forwarded.summary.startswith("GET /admin%3Bx=1 ")

    async def test_literal_path_is_denied(self):
        async with RawServer() as server:
            response = await self.get(server, "GET /admin", "/admin")
        assert response["status"] == 403
        assert server.requests == []
