from datetime import UTC, datetime, timedelta
from unittest.mock import ANY, Mock

import orjson
import pytest
from freezegun import freeze_time
from multidict import MultiDict

from harp.http import HttpRequest
from harp.utils.testing.communicators import ASGICommunicator
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers.transactions import TransactionsController
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin


class TransactionsControllerTestFixtureMixin:
    @pytest.fixture
    def controller(self, sql_storage):
        return TransactionsController(storage=sql_storage, handle_errors=False)


class TestTransactionsController(TransactionsControllerTestFixtureMixin, StorageTestFixtureMixin):
    async def test_get_returns_404_when_transaction_not_found(self, controller: TransactionsController):
        request = Mock(spec=HttpRequest, query=MultiDict(), extensions={"user": "anonymous"})
        response = await controller.get(request, "non-existent-id")
        assert response.status == 404

    async def test_filters_using_handler(self, controller: TransactionsController):
        request = Mock(spec=HttpRequest, query=MultiDict())
        response = await controller.filters(request)

        # todo this format may/will change, but we add this test to ensure we start to be meticulous about quality
        assert response == {
            "endpoint": {"current": None, "values": ANY},
            "flag": {"current": None, "values": ANY, "fallbackName": ANY},
            "method": {"current": None, "values": ANY},
            "status": {"current": None, "values": ANY},
            "tpdex": {"current": {"min": ANY, "max": ANY}, "values": ANY},
        }

    async def test_filters_meta_updated(self, controller: TransactionsController):
        with freeze_time("2024-01-01 12:00:00"):
            await self.create_transaction(controller.storage, endpoint="foo")

            request = Mock(spec=HttpRequest, query=MultiDict())
            response = await controller.filters(request)

            assert response["endpoint"]["values"] == [{"count": 1, "name": "foo"}]

            # Create two more transactions
            await self.create_transaction(controller.storage, endpoint="foo")
            await self.create_transaction(controller.storage, endpoint="foo")

        # Check the count again
        with freeze_time("2024-01-01 12:00:20"):
            # Check the count again
            response = await controller.filters(request)
            assert response["endpoint"]["values"] == [{"count": 1, "name": "foo"}]

        # Move forward in time by 2 minutes
        with freeze_time("2024-01-01 12:02:00"):
            # Check the count again
            response = await controller.filters(request)
            assert response["endpoint"]["values"] == [{"count": 3, "name": "foo"}]


class TestTransactionsControllerFlags(TransactionsControllerTestFixtureMixin, StorageTestFixtureMixin):
    def request(self, method):
        return Mock(spec=HttpRequest, method=method, query=MultiDict(), extensions={"user": "anonymous"})

    async def flags_of(self, controller: TransactionsController, transaction_id):
        transaction = await controller.storage.get_transaction(transaction_id, username="anonymous")
        return transaction.extras.get("flags", [])

    async def test_put_flag_twice_keeps_one_flag(self, controller: TransactionsController):
        transaction = await self.create_transaction(controller.storage)

        first = await controller.set_user_flag(self.request("PUT"), transaction.id, "favorite")
        second = await controller.set_user_flag(self.request("PUT"), transaction.id, "favorite")

        assert first.status == 200
        assert second.status == 200
        assert await self.flags_of(controller, transaction.id) == ["favorite"]

    async def test_delete_removes_only_the_named_flag(self, controller: TransactionsController, monkeypatch):
        from harp_apps.storage.models import flags

        monkeypatch.setitem(flags.FLAGS_BY_NAME, "other", 2)
        monkeypatch.setitem(flags.FLAGS_BY_TYPE, 2, "other")
        transaction = await self.create_transaction(controller.storage)
        await controller.set_user_flag(self.request("PUT"), transaction.id, "favorite")
        await controller.set_user_flag(self.request("PUT"), transaction.id, "other")

        response = await controller.set_user_flag(self.request("DELETE"), transaction.id, "other")

        assert response.status == 200
        assert await self.flags_of(controller, transaction.id) == ["favorite"]

    async def test_delete_flag_not_set_answers_2xx(self, controller: TransactionsController):
        transaction = await self.create_transaction(controller.storage)

        response = await controller.set_user_flag(self.request("DELETE"), transaction.id, "favorite")

        assert response.status == 200

    async def test_unknown_flag_answers_400(self, controller: TransactionsController):
        transaction = await self.create_transaction(controller.storage)

        response = await controller.set_user_flag(self.request("PUT"), transaction.id, "nope")

        assert response.status == 400

    async def test_unknown_transaction_answers_404(self, controller: TransactionsController):
        for method in ("PUT", "DELETE"):
            response = await controller.set_user_flag(self.request(method), "missing", "favorite")
            assert response.status == 404


class TestTransactionsControllerThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    async def test_filters_using_asgi(self, client: ASGICommunicator):
        # todo this is probably not the right place, we're unit testing a controller, should we really duplicate tests
        # to also go through asgi ? Let's think about this, there is no real value of aving two tests doing the same
        # with an additional layer here.
        response = await client.http_get("/api/transactions/filters")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)

        # todo this format may/will change, but we add this test to ensure we start to be meticulous about quality
        assert orjson.loads(response["body"]) == {
            "endpoint": {"current": None, "values": ANY},
            "flag": {"current": None, "values": ANY, "fallbackName": ANY},
            "method": {"current": None, "values": ANY},
            "status": {"current": None, "values": ANY},
            "tpdex": {"current": {"min": ANY, "max": ANY}, "values": ANY},
        }


class TestTransactionsJsonThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    """The JSON the dashboard frontend reads, pinned."""

    async def _create(self, sql_storage):
        with freeze_time("2024-01-01 12:00:00"):
            transaction = await self.create_transaction(
                sql_storage,
                id="tx-json-1",
                endpoint="foo",
                finished_at=datetime(2024, 1, 1, 12, 0, 1, 500000, tzinfo=UTC),
                elapsed=1.5,
                tpdex=87,
                extras={"method": "GET", "status_class": "2"},
            )
            # create_transaction does not persist tags: use the storage's own API
            await sql_storage.transactions.set_tags(transaction, {"a": "b"})
            await self.create_message(
                sql_storage,
                transaction_id=transaction.id,
                kind="request",
                summary="GET / HTTP/1.1",
                headers="accept: */*",
                body="",
            )
        return transaction

    async def _create_unfinished(self, sql_storage):
        with freeze_time("2024-01-01 12:00:00"):
            return await self.create_transaction(
                sql_storage, id="tx-json-2", endpoint="foo", started_at=datetime(2024, 1, 1, 12, 0, 5, tzinfo=UTC)
            )

    async def test_detail_json(self, client: ASGICommunicator, sql_storage, snapshot):
        transaction = await self._create(sql_storage)
        response = await client.http_get(f"/api/transactions/{transaction.id}")

        assert response["status"] == 200
        assert orjson.loads(response["body"]) == snapshot

    async def test_detail_json_unfinished(self, client: ASGICommunicator, sql_storage, snapshot):
        transaction = await self._create_unfinished(sql_storage)
        response = await client.http_get(f"/api/transactions/{transaction.id}")

        assert response["status"] == 200
        assert orjson.loads(response["body"]) == snapshot

    async def test_list_json(self, client: ASGICommunicator, sql_storage, snapshot):
        await self._create(sql_storage)
        await self._create_unfinished(sql_storage)
        response = await client.http_get("/api/transactions")

        assert response["status"] == 200
        assert orjson.loads(response["body"]) == snapshot


class TestTransactionsListTimeRangeThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)

    async def _list(self, client: ASGICommunicator, query: str):
        response = await client.http_get(f"/api/transactions?{query}")
        return response["status"], orjson.loads(response["body"])

    async def _at(self, sql_storage, minutes: int, id: str):
        return await self.create_transaction(sql_storage, id=id, started_at=self.T0 + timedelta(minutes=minutes))

    async def test_range_is_closed_on_from_and_open_on_to(self, client: ASGICommunicator, sql_storage):
        await self._at(sql_storage, -1, "tx-before")
        await self._at(sql_storage, 0, "tx-from")
        await self._at(sql_storage, 5, "tx-inside")
        await self._at(sql_storage, 10, "tx-to")

        status, body = await self._list(client, "from=2026-10-01T12:00:00Z&to=2026-10-01T12:10:00Z")

        assert status == 200
        assert [item["id"] for item in body["items"]] == ["tx-inside", "tx-from"]
        assert body["total"] == 2

    async def test_either_bound_is_optional(self, client: ASGICommunicator, sql_storage):
        await self._at(sql_storage, -5, "tx-early")
        await self._at(sql_storage, 5, "tx-late")

        _, only_from = await self._list(client, "from=2026-10-01T12:00:00Z")
        _, only_to = await self._list(client, "to=2026-10-01T12:00:00Z")

        assert [item["id"] for item in only_from["items"]] == ["tx-late"]
        assert [item["id"] for item in only_to["items"]] == ["tx-early"]

    async def test_naive_values_are_utc(self, client: ASGICommunicator, sql_storage):
        await self._at(sql_storage, 5, "tx-inside")
        await self._at(sql_storage, 15, "tx-outside")

        _, body = await self._list(client, "from=2026-10-01T12:00:00&to=2026-10-01T12:10:00")

        assert [item["id"] for item in body["items"]] == ["tx-inside"]

    @pytest.mark.parametrize("name", ["from", "to"])
    async def test_garbage_answers_400_naming_the_parameter(self, client: ASGICommunicator, name):
        status, body = await self._list(client, f"{name}=garbage")

        assert status == 400
        assert name in body["error"]
