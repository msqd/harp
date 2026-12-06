import respx
from httpx import Response

from harp.models.redaction import REDACTED
from harp.utils.testing.communicators import ASGICommunicator
from harp_apps.storage.types import IBlobStorage, IStorage
from harp_apps.storage.worker import StorageAsyncWorkerQueue

from .._base import BaseRulesFlowTest

URL = "http://upstream.test"


class TestForwardedRequest(BaseRulesFlowTest):
    """The headers HARP sent upstream are stored apart from the ones the client sent (#570)."""

    applications = ["http_client", "proxy", "rules", "storage"]

    async def run(self, *, on_request=None, url=URL, headers=()):
        rules = {"on_request": on_request} if on_request else {}
        system = await self.create_system(
            {
                "http_client": {"transport": {"type": "httpx.AsyncHTTPTransport"}},  # respx mocks httpx
                "proxy": {"endpoints": [{"name": "up", "port": 80, "url": url}]},
                "rules": {"*": {"*": rules}} if rules else {},
            },
            mock=lambda ctx: None,
        )
        client = ASGICommunicator(system.asgi_app)
        await client.asgi_lifespan_startup()
        await client.http_get("/x", headers=[(b"x-client", b"1"), *headers])
        await system.provider.get(StorageAsyncWorkerQueue).wait_until_empty()

        blobs = system.provider.get(IBlobStorage)
        (transaction,) = await system.provider.get(IStorage).get_transaction_list(
            username="anonymous", with_messages=True
        )
        self.messages = {m.kind: m for m in transaction.messages}
        stored = {}
        for message in transaction.messages:
            stored[message.kind] = (await blobs.get(message.headers)).data.decode() if message.headers else None
        return stored, [m.kind for m in transaction.messages]

    @respx.mock
    async def test_rule_header_is_in_the_forwarded_message_only(self):
        respx.get(f"{URL}/x").mock(return_value=Response(200, content=b"ok"))

        stored, _ = await self.run(on_request="request.headers['X-Rule'] = 'yes'")

        assert "x-rule: yes" in stored["forwarded-request"].lower()
        assert "x-client: 1" in stored["forwarded-request"].lower()
        assert "x-rule" not in stored["request"].lower()
        assert "x-client: 1" in stored["request"].lower()
        assert self.messages["forwarded-request"].body is None

    @respx.mock
    async def test_injected_authorization_is_redacted(self):
        respx.get(f"{URL}/x").mock(return_value=Response(200, content=b"ok"))

        stored, _ = await self.run(on_request="request.headers['Authorization'] = 'Bearer injected-secret'")

        assert f"Authorization: {REDACTED}" in stored["forwarded-request"]
        assert "injected-secret" not in stored["forwarded-request"]
        assert "injected-secret" not in stored["request"]

    @respx.mock
    async def test_endpoint_credentials_are_redacted(self):
        respx.get(f"{URL}/x").mock(return_value=Response(200, content=b"ok"))

        stored, _ = await self.run(url="http://user:s3cret@upstream.test")

        assert f"authorization: {REDACTED}" in stored["forwarded-request"]
        assert "s3cret" not in stored["forwarded-request"]
        assert "dXNlcjpzM2NyZXQ" not in stored["forwarded-request"]

    @respx.mock
    async def test_no_store_request_leaves_the_forwarded_message_without_headers(self):
        respx.get(f"{URL}/x").mock(return_value=Response(200, content=b"ok"))

        stored, kinds = await self.run(headers=[(b"cache-control", b"no-store")])

        assert "forwarded-request" in kinds
        assert stored["forwarded-request"] is None

    @respx.mock
    async def test_rule_injected_no_store_is_honoured(self):
        respx.get(f"{URL}/x").mock(return_value=Response(200, content=b"ok"))

        stored, _ = await self.run(on_request="request.headers['Cache-Control'] = 'no-store'")

        assert stored["request"] is None
        assert stored["forwarded-request"] is None

    @respx.mock
    async def test_skip_request_markers_apply_to_the_forwarded_message(self):
        respx.get(f"{URL}/x").mock(return_value=Response(200, content=b"ok"))

        _, kinds = await self.run(on_request="transaction.markers.add('skip-request-storage')")
        assert kinds == ["response"]

        stored, _ = await self.run(on_request="transaction.markers.add('skip-request-headers-storage')")
        assert stored["request"] is None
        assert stored["forwarded-request"] is None

    @respx.mock
    async def test_no_forwarded_message_when_a_rule_answers(self):
        _, kinds = await self.run(on_request="from harp.http import HttpResponse\nresponse = HttpResponse('hi')")

        assert "forwarded-request" not in kinds
        assert "request" in kinds
