from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import json
import pytest
from freezegun import freeze_time
from multidict import MultiDict

from harp.http import HttpRequest
from harp.utils.testing.communicators import ASGICommunicator
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers.transactions import TransactionsController
from harp_apps.dashboard.filters.base import MAX_FACET_VALUES
from harp_apps.dashboard.filters.transaction_tag import MAX_TAG_KEYS
from harp_apps.dashboard.tests._mixins import as_json
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin

METHODS = [{"name": name, "count": 0} for name in ("GET", "POST", "PUT", "DELETE", "PATCH")]
STATUSES = [{"name": name, "count": 0} for name in ("2xx", "3xx", "4xx", "5xx", "ERR")]
EMPTY_FLAGS = [{"name": "favorite", "count": 0}, {"name": "NULL", "count": 0}]


class TransactionsControllerTestFixtureMixin:
    @pytest.fixture
    def controller(self, sql_storage):
        return TransactionsController(storage=sql_storage)


class TestTransactionsController(TransactionsControllerTestFixtureMixin, StorageTestFixtureMixin):
    async def test_get_returns_404_when_transaction_not_found(self, controller: TransactionsController):
        request = Mock(spec=HttpRequest, query=MultiDict(), extensions={"user": "anonymous"})
        response = await controller.get(request, "non-existent-id")
        assert response.status == 404

    async def test_filters_using_handler(self, controller: TransactionsController):
        request = Mock(spec=HttpRequest, query=MultiDict(), extensions={"user": "anonymous"})
        response = as_json(await controller.filters(request))

        # todo this format may/will change, but we add this test to ensure we start to be meticulous about quality
        assert response == {
            "endpoint": {"current": None, "values": []},
            "flag": {
                "current": None,
                "values": EMPTY_FLAGS,
                "fallbackName": "no flag",
            },
            "method": {"current": None, "values": METHODS},
            "status": {"current": None, "values": STATUSES},
            "tpdex": {"current": {"min": None, "max": None}, "values": ["min", "max"]},
            "tags": {"current": None, "values": {}},
        }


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

        assert as_json(first) == as_json(second) == {"success": True}
        assert await self.flags_of(controller, transaction.id) == ["favorite"]

    async def test_delete_removes_only_the_named_flag(self, controller: TransactionsController, monkeypatch):
        from harp_apps.storage.models import flags

        monkeypatch.setitem(flags.FLAGS_BY_NAME, "other", 2)
        monkeypatch.setitem(flags.FLAGS_BY_TYPE, 2, "other")
        transaction = await self.create_transaction(controller.storage)
        await controller.set_user_flag(self.request("PUT"), transaction.id, "favorite")
        await controller.set_user_flag(self.request("PUT"), transaction.id, "other")

        response = await controller.set_user_flag(self.request("DELETE"), transaction.id, "other")

        assert as_json(response) == {"success": True}
        assert await self.flags_of(controller, transaction.id) == ["favorite"]

    async def test_delete_flag_not_set_answers_2xx(self, controller: TransactionsController):
        transaction = await self.create_transaction(controller.storage)

        response = await controller.set_user_flag(self.request("DELETE"), transaction.id, "favorite")

        assert as_json(response) == {"success": True}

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
        assert json.loads(response["body"]) == {
            "endpoint": {"current": None, "values": []},
            "flag": {
                "current": None,
                "values": EMPTY_FLAGS,
                "fallbackName": "no flag",
            },
            "method": {"current": None, "values": METHODS},
            "status": {"current": None, "values": STATUSES},
            "tpdex": {"current": {"min": None, "max": None}, "values": ["min", "max"]},
            "tags": {"current": None, "values": {}},
        }


class TestTransactionsFilterCountsThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    """``GET /api/transactions/filters`` counts follow the search and the period of the list."""

    T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)

    async def at(self, sql_storage, minutes=0, *, method="GET", status="2xx", **kwargs):
        return await self.create_transaction(
            sql_storage,
            started_at=self.T0 + timedelta(minutes=minutes),
            extras={"method": method, "status_class": status},
            **kwargs,
        )

    async def filters(self, client: ASGICommunicator, query: str = ""):
        response = await client.http_get(f"/api/transactions/filters?{query}")
        assert response["status"] == 200
        return json.loads(response["body"])

    @staticmethod
    def counts(payload, facet):
        return {value["name"]: value["count"] for value in payload[facet]["values"]}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_whole_payload(self, controller, client):
        starred = await self.at(controller.storage, endpoint="a", method="GET", status="2xx")
        await self.at(controller.storage, endpoint="b", method="POST", status="5xx")
        await controller.storage.set_user_flag(transaction_id=starred.id, username="anonymous", flag=1)

        assert await self.filters(client, "method=GET") == {
            "endpoint": {"current": None, "values": [{"name": "a", "count": 1}, {"name": "b", "count": 1}]},
            "flag": {
                "current": None,
                "values": [{"name": "favorite", "count": 1}, {"name": "NULL", "count": 1}],
                "fallbackName": "no flag",
            },
            "method": {
                "current": ["GET"],
                "values": [{**value, "count": 1 if value["name"] in ("GET", "POST") else 0} for value in METHODS],
            },
            "status": {
                "current": None,
                "values": [{**value, "count": 1 if value["name"] in ("2xx", "5xx") else 0} for value in STATUSES],
            },
            "tpdex": {"current": {"min": None, "max": None}, "values": ["min", "max"]},
            "tags": {"current": None, "values": {}},
        }

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_differ_per_search(self, controller, client):
        await self.at(controller.storage, endpoint="needle")
        await self.at(controller.storage, endpoint="hay", method="POST")

        assert self.counts(await self.filters(client, "search=needle"), "method")["POST"] == 0
        assert self.counts(await self.filters(client, "search=hay"), "method")["POST"] == 1
        assert self.counts(await self.filters(client, "search=needle"), "method")["POST"] == 0

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_counts_follow_the_period(self, controller, client):
        await self.at(controller.storage, -5, endpoint="old")
        await self.at(controller.storage, 5, endpoint="new")

        payload = await self.filters(client, "from=2026-10-01T12:00:00Z&to=2026-10-01T12:10:00Z")

        assert self.counts(payload, "endpoint") == {"old": 0, "new": 1}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_selected_sibling_does_not_narrow_counts(self, controller, client):
        await self.at(controller.storage, method="GET", status="5xx")
        await self.at(controller.storage, method="POST", status="2xx")

        payload = await self.filters(client, "method=GET&status=5xx&endpoint=/")

        assert self.counts(payload, "method")["POST"] == 1
        assert self.counts(payload, "status")["2xx"] == 1
        assert self.counts(payload, "endpoint") == {"/": 2}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_search_with_nul_byte(self, controller, client):
        await self.at(controller.storage, endpoint="ab")
        await self.at(controller.storage, endpoint="other")

        assert self.counts(await self.filters(client, "search=a%00b"), "endpoint") == {"ab": 1, "other": 0}

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_invalid_range_is_a_client_error(self, controller, client):
        response = await client.http_get("/api/transactions/filters?from=nope")

        assert response["status"] == 400


class TestTransactionsListFiltersThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    """Every list filter, asked of ``GET /api/transactions`` alone (no ``/filters`` call before)."""

    async def endpoints_of(self, client: ASGICommunicator, query: str):
        response = await client.http_get("/api/transactions/" + query)
        assert response["status"] == 200
        body = json.loads(response["body"])
        assert body["total"] == len(body["items"])
        return sorted(item["endpoint"] for item in body["items"])

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_endpoint_before_sidebar_loaded(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="foo")
        await self.create_transaction(controller.storage, endpoint="bar")

        assert await self.endpoints_of(client, "?endpoint=foo") == ["foo"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_endpoint_created_after_sidebar_loaded(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="foo")
        await client.http_get("/api/transactions/filters")
        await self.create_transaction(controller.storage, endpoint="fresh")

        assert await self.endpoints_of(client, "?endpoint=fresh") == ["fresh"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_unknown_endpoint_lists_nothing(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="foo")

        assert await self.endpoints_of(client, "?endpoint=nope") == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_endpoint_with_nul_byte(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="ab")
        await self.create_transaction(controller.storage, endpoint="other")

        assert await self.endpoints_of(client, "?endpoint=a%00b") == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_empty_endpoint_lists_everything(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="foo")
        await self.create_transaction(controller.storage, endpoint="bar")

        assert await self.endpoints_of(client, "?endpoint=") == ["bar", "foo"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_duplicate_endpoints(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="foo")
        await self.create_transaction(controller.storage, endpoint="bar")

        assert await self.endpoints_of(client, "?endpoint=foo,foo&endpoint=foo") == ["foo"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("path", ["/api/transactions/", "/api/transactions/filters"])
    async def test_too_many_endpoints_is_a_client_error(self, controller, client, path):
        query = ",".join(f"e{i}" for i in range(MAX_FACET_VALUES + 1))
        response = await client.http_get(f"{path}?endpoint={query}")

        assert response["status"] == 400
        assert json.loads(response["body"]) == {
            "status": 400,
            "code": "invalid_parameter",
            "message": f"Too many values for the endpoint filter (at most {MAX_FACET_VALUES})",
        }

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_method(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="get", extras={"method": "GET"})
        await self.create_transaction(controller.storage, endpoint="post", extras={"method": "POST"})

        assert await self.endpoints_of(client, "?method=POST") == ["post"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_remote(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="a", extras={"remote": "http://a.example/"})
        await self.create_transaction(controller.storage, endpoint="b", extras={"remote": "http://b.example/"})
        await self.create_transaction(controller.storage, endpoint="none")

        assert await self.endpoints_of(client, "?remote=http://b.example/") == ["b"]
        assert await self.endpoints_of(client, "?remote=http://a.example/&remote=http://b.example/") == ["a", "b"]
        assert await self.endpoints_of(client, "?remote=http://nope.example/") == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_remote_is_combined_with_the_other_filters(self, controller, client):
        remote = {"remote": "http://a.example/"}
        await self.create_transaction(controller.storage, endpoint="get", extras={"method": "GET", **remote})
        await self.create_transaction(controller.storage, endpoint="post", extras={"method": "POST", **remote})
        await self.create_transaction(
            controller.storage, endpoint="other", extras={"method": "POST", "remote": "http://b.example/"}
        )

        assert await self.endpoints_of(client, "?remote=http://a.example/&method=POST") == ["post"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_remote_with_a_comma_is_matched_whole(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="a", extras={"remote": "http://a.example/x,y"})

        assert await self.endpoints_of(client, "?remote=http://a.example/x,y") == ["a"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_remote_is_returned_by_the_list_and_by_the_detail(self, controller, client):
        created = await self.create_transaction(
            controller.storage, endpoint="a", extras={"remote": "http://a.example/"}
        )

        listed = json.loads((await client.http_get("/api/transactions/"))["body"])
        detail = json.loads((await client.http_get(f"/api/transactions/{created.id}"))["body"])

        assert listed["items"][0]["extras"]["remote"] == "http://a.example/"
        assert detail["extras"]["remote"] == "http://a.example/"

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_status(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="ok", extras={"status_class": "2xx"})
        await self.create_transaction(controller.storage, endpoint="ko", extras={"status_class": "5xx"})

        assert await self.endpoints_of(client, "?status=5xx") == ["ko"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_flag(self, controller, client):
        starred = await self.create_transaction(controller.storage, endpoint="starred")
        await self.create_transaction(controller.storage, endpoint="plain")
        await controller.storage.set_user_flag(transaction_id=starred.id, username="anonymous", flag=1, value=True)

        assert await self.endpoints_of(client, "?flag=favorite") == ["starred"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_tpdex(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="slow", tpdex=10)
        await self.create_transaction(controller.storage, endpoint="fast", tpdex=90)

        assert await self.endpoints_of(client, "?tpdexmin=50") == ["fast"]
        assert await self.endpoints_of(client, "?tpdexmax=50") == ["slow"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_search(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="needle")
        await self.create_transaction(controller.storage, endpoint="hay")

        assert await self.endpoints_of(client, "?search=needle") == ["needle"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_search_with_nul_byte(self, controller, client):
        await self.create_transaction(controller.storage, endpoint="ab")
        await self.create_transaction(controller.storage, endpoint="other")

        assert await self.endpoints_of(client, "?search=a%00b") == ["ab"]


class TestTransactionsTagsThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    """The ``tag`` filter of the list and the ``tags`` facet, over the same scope."""

    T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)

    async def tagged(self, sql_storage, endpoint, minutes=0, **tags):
        transaction = await self.create_transaction(
            sql_storage, endpoint=endpoint, started_at=self.T0 + timedelta(minutes=minutes)
        )
        if tags:
            await sql_storage.transactions.set_tags(transaction, tags)
        return transaction

    async def get(self, client: ASGICommunicator, path: str):
        response = await client.http_get(path)
        assert response["status"] == 200
        return json.loads(response["body"])

    async def endpoints_of(self, client: ASGICommunicator, query: str):
        body = await self.get(client, "/api/transactions/?" + query)
        assert body["total"] == len(body["items"])
        return sorted(item["endpoint"] for item in body["items"])

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_both_pairs_must_be_carried(self, controller, client):
        await self.tagged(controller.storage, "both", client="acme", env="prod")
        await self.tagged(controller.storage, "one", client="acme", env="dev")

        assert await self.endpoints_of(client, "tag=client:acme&tag=env:prod") == ["both"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_values_of_one_key_match_any(self, controller, client):
        await self.tagged(controller.storage, "acme", client="acme")
        await self.tagged(controller.storage, "globex", client="globex")
        await self.tagged(controller.storage, "other", client="other")

        assert await self.endpoints_of(client, "tag=client:acme&tag=client:globex") == ["acme", "globex"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_unknown_tag_lists_nothing(self, controller, client):
        await self.tagged(controller.storage, "acme", client="acme")

        assert await self.endpoints_of(client, "tag=unknown:x") == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_splits_on_the_first_colon(self, controller, client):
        await self.tagged(controller.storage, "url", target="http://host:80")

        assert await self.endpoints_of(client, "tag=target:http://host:80") == ["url"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_value_with_a_comma_is_not_split(self, controller, client):
        await self.tagged(controller.storage, "list", region="eu,us")
        await self.tagged(controller.storage, "eu", region="eu")

        assert await self.endpoints_of(client, "tag=region:eu,us") == ["list"]

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_combines_with_other_filters_search_and_range(self, controller, client):
        await self.tagged(controller.storage, "needle", 5, client="acme")
        await self.tagged(controller.storage, "hay", 5, client="acme")
        await self.tagged(controller.storage, "outside", -5, client="acme")

        query = "tag=client:acme&search=needle&from=2026-10-01T12:00:00Z&to=2026-10-01T12:10:00Z&endpoint=needle"
        assert await self.endpoints_of(client, query) == ["needle"]
        assert await self.endpoints_of(client, "tag=client:acme&endpoint=hay&search=needle") == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_nul_byte_matches_nothing(self, controller, client):
        await self.tagged(controller.storage, "acme", client="acme")

        assert await self.endpoints_of(client, "tag=client:ac%00me") == []
        assert await self.endpoints_of(client, "tag=cl%00ient:acme") == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("pair", ["acme", ":acme", "%00"])
    async def test_malformed_pair_is_a_client_error(self, controller, client, pair):
        for path in ("/api/transactions/", "/api/transactions/filters"):
            response = await client.http_get(f"{path}?tag={pair}")
            assert response["status"] == 400

    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("path", ["/api/transactions/", "/api/transactions/filters"])
    async def test_too_many_pairs_is_a_client_error(self, controller, client, path):
        query = "&".join(f"tag=k:{index}" for index in range(MAX_FACET_VALUES + 1))

        assert (await client.http_get(f"{path}?{query}"))["status"] == 400

    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("path", ["/api/transactions/", "/api/transactions/filters"])
    async def test_too_many_distinct_keys_is_a_client_error(self, controller, client, path):
        at_limit = "&".join(f"tag=k{index}:v" for index in range(MAX_TAG_KEYS))

        assert (await client.http_get(f"{path}?{at_limit}"))["status"] == 200
        assert (await client.http_get(f"{path}?{at_limit}&tag=extra:v"))["status"] == 400
        # many values of one key stay allowed
        many_values = "&".join(f"tag=k:{index}" for index in range(MAX_FACET_VALUES))
        assert (await client.http_get(f"{path}?{many_values}"))["status"] == 200

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_facet_lists_values_with_counts_and_current(self, controller, client):
        await self.tagged(controller.storage, "a", client="acme", env="prod")
        await self.tagged(controller.storage, "b", client="globex", env="prod")
        await self.tagged(controller.storage, "c", client="globex")

        payload = await self.get(client, "/api/transactions/filters?tag=client:acme")

        assert payload["tags"] == {
            "current": {"client": ["acme"]},
            "values": {
                "client": [{"name": "globex", "count": 2}, {"name": "acme", "count": 1}],
                "env": [{"name": "prod", "count": 2}],
            },
        }

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_facet_counts_agree_with_the_list(self, controller, client):
        await self.tagged(controller.storage, "needle", 5, client="acme")
        await self.tagged(controller.storage, "needle", 6, client="acme")
        await self.tagged(controller.storage, "hay", 7, client="acme")
        await self.tagged(controller.storage, "needle", -5, client="acme")
        await self.tagged(controller.storage, "needle", 8, client="acme", env="prod")
        scope = "search=needle&from=2026-10-01T12:00:00Z&to=2026-10-01T12:10:00Z"

        facet = (await self.get(client, f"/api/transactions/filters?{scope}"))["tags"]["values"]
        listed = await self.get(client, f"/api/transactions/?{scope}&tag=client:acme")
        listed_prod = await self.get(client, f"/api/transactions/?{scope}&tag=env:prod")

        assert facet["client"] == [{"name": "acme", "count": listed["total"]}]
        assert facet["env"] == [{"name": "prod", "count": listed_prod["total"]}]
        assert listed["total"] == 3


class TestTransactionsNulBytesThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    """An identifier holding a NUL byte matches nothing (never the record without it); no 500 on any backend."""

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_cursor_with_nul_byte_answers_400(self, controller, client):
        await self.create_transaction(controller.storage, id="ab", endpoint="ab")

        response = await client.http_get("/api/transactions/?page=2&cursor=a%00b")

        assert response["status"] == 400

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_get_with_nul_byte_in_id_is_not_found(self, controller, client):
        await self.create_transaction(controller.storage, id="ab", endpoint="ab")

        assert (await client.http_get("/api/transactions/a%00b"))["status"] == 404

    @parametrize_with_database_urls("sqlite", "postgresql")
    @pytest.mark.parametrize("method", ["PUT", "DELETE"])
    async def test_flag_with_nul_byte_in_id_is_not_found_and_flags_nothing(self, controller, client, method):
        await self.create_transaction(controller.storage, id="ab", endpoint="ab")

        response = await client.http_request(method, "/api/transactions/a%00b/flags/favorite")
        flagged = await client.http_get("/api/transactions/?flag=favorite")

        assert response["status"] == 404
        assert json.loads(flagged["body"])["items"] == []

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_page_not_a_number_answers_400(self, controller, client):
        response = await client.http_get("/api/transactions/?page=abc")

        assert response["status"] == 400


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
                ttfb=0.5,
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
                sql_storage,
                id="tx-json-2",
                endpoint="foo",
                started_at=datetime(2024, 1, 1, 12, 0, 5, tzinfo=UTC),
                finished_at=None,
            )

    async def test_detail_json(self, client: ASGICommunicator, sql_storage, snapshot):
        transaction = await self._create(sql_storage)
        response = await client.http_get(f"/api/transactions/{transaction.id}")

        assert response["status"] == 200
        assert json.loads(response["body"]) == snapshot

    async def test_detail_json_unfinished(self, client: ASGICommunicator, sql_storage, snapshot):
        transaction = await self._create_unfinished(sql_storage)
        response = await client.http_get(f"/api/transactions/{transaction.id}")

        assert response["status"] == 200
        assert json.loads(response["body"]) == snapshot

    async def test_list_json(self, client: ASGICommunicator, sql_storage, snapshot):
        await self._create(sql_storage)
        await self._create_unfinished(sql_storage)
        response = await client.http_get("/api/transactions")

        assert response["status"] == 200
        assert json.loads(response["body"]) == snapshot


class TestTransactionsListTimeRangeThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    T0 = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)

    async def _list(self, client: ASGICommunicator, query: str):
        response = await client.http_get(f"/api/transactions?{query}")
        return response["status"], json.loads(response["body"])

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
        assert name in body["message"]

    @pytest.mark.parametrize("name", ["from", "to"])
    @pytest.mark.parametrize("value", ["9999-12-31T23:59:59-05:00", "0001-01-01T00:00:00%2B14:00"])
    async def test_out_of_range_after_utc_conversion_answers_400(self, client: ASGICommunicator, name, value):
        status, body = await self._list(client, f"{name}={value}")

        assert status == 400
        assert name in body["message"]

    async def test_blank_bounds_are_absent(self, client: ASGICommunicator, sql_storage):
        await self._at(sql_storage, -5, "tx-early")
        await self._at(sql_storage, 5, "tx-late")

        status, body = await self._list(client, "from=&to=")

        assert status == 200
        assert body["total"] == 2


class TestTransactionsInProgressThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    """``GET /api/transactions`` leaves out transactions in progress and counts them; the facets follow."""

    async def _get(self, client: ASGICommunicator, path: str):
        response = await client.http_get(path)
        assert response["status"] == 200
        return json.loads(response["body"])

    async def _started(self, sql_storage, age: timedelta, id: str, *, finished: bool = False, **kwargs):
        started_at = datetime.now(UTC) - age
        return await self.create_transaction(
            sql_storage,
            id=id,
            started_at=started_at,
            finished_at=started_at + timedelta(seconds=1) if finished else None,
            **kwargs,
        )

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_list_excludes_in_progress_and_counts_them(self, client: ASGICommunicator, sql_storage):
        await self._started(sql_storage, timedelta(seconds=30), "tx-done", finished=True)
        await self._started(sql_storage, timedelta(seconds=20), "tx-running")

        body = await self._get(client, "/api/transactions")

        assert [item["id"] for item in body["items"]] == ["tx-done"]
        assert body["total"] == 1
        assert body["inProgress"] == 1

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_abandoned_is_listed_with_its_marker_and_not_counted(self, client: ASGICommunicator, sql_storage):
        await self._started(sql_storage, timedelta(minutes=6), "tx-lost")

        body = await self._get(client, "/api/transactions")

        assert [(item["id"], item["markers"]) for item in body["items"]] == [("tx-lost", ["abandoned"])]
        assert body["inProgress"] == 0

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_in_progress_follows_the_search(self, client: ASGICommunicator, sql_storage):
        await self._started(sql_storage, timedelta(seconds=20), "tx-1", endpoint="needle")
        await self._started(sql_storage, timedelta(seconds=20), "tx-2", endpoint="hay")

        body = await self._get(client, "/api/transactions?search=needle")

        assert body["inProgress"] == 1

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_facets_leave_out_in_progress_like_the_list(self, client: ASGICommunicator, sql_storage):
        await self._started(sql_storage, timedelta(seconds=30), "tx-done", finished=True, endpoint="a")
        await self._started(sql_storage, timedelta(seconds=20), "tx-running", endpoint="a")

        payload = await self._get(client, "/api/transactions/filters")
        listed = await self._get(client, "/api/transactions")

        assert {v["name"]: v["count"] for v in payload["endpoint"]["values"]} == {"a": listed["total"]} == {"a": 1}


class TestTransactionsFlagFilterWithoutAuthenticationThroughASGI(
    TransactionsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_list_filters_on_the_anonymous_flags(self, controller, client):
        storage = controller.storage
        await storage.create_users(["alice"])
        mine = await self.create_transaction(storage, id="a")
        theirs = await self.create_transaction(storage, id="b")
        await storage.set_user_flag(transaction_id=mine.id, username="anonymous", flag=1)
        await storage.set_user_flag(transaction_id=theirs.id, username="alice", flag=1)

        async def listed(query):
            response = await client.http_get(f"/api/transactions/?{query}")
            payload = json.loads(response["body"])
            return sorted(item["id"] for item in payload["items"]), payload["total"]

        assert await listed("flag=favorite") == (["a"], 1)
        assert await listed("flag=NULL") == (["b"], 1)
        assert await listed("flag=favorite,NULL") == (["a", "b"], 2)
        # an unknown value is ignored by the dashboard: nothing is filtered
        assert await listed("flag=nope") == (["a", "b"], 2)
