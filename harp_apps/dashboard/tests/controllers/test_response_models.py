"""
Every handler of the dashboard API returns a model, which is what the frontend types are generated from. The JSON these
models serialize to is recorded in ``test_recorded_responses.py``.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from multidict import MultiDict
from pydantic import ValidationError

from harp.http import HttpRequest
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.views.json import serialize
from harp_apps.dashboard.controllers.errors import api_error
from harp_apps.dashboard.controllers.models.errors import ApiError
from harp_apps.dashboard.controllers.models.overview import Overview, OverviewSummary
from harp_apps.dashboard.controllers.models.system import (
    System,
    SystemDependencies,
    SystemProxy,
    SystemSettings,
    SystemStorage,
)
from harp_apps.dashboard.controllers.models.transactions import (
    Transaction,
    TransactionFilters,
    TransactionFlagUpdate,
    TransactionList,
)
from harp_apps.dashboard.controllers.overview import OverviewController
from harp_apps.dashboard.controllers.system import SystemController
from harp_apps.dashboard.controllers.transactions import TransactionsController
from harp_apps.dashboard.tests._mixins import SystemControllerTestFixtureMixin
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin


def request(method="GET", **query):
    return Mock(spec=HttpRequest, method=method, query=MultiDict(query), extensions={"user": None})


class TestSystemHandlers(SystemControllerTestFixtureMixin):
    @parametrize_with_database_urls("sqlite")
    async def test_return_models(self, controller: SystemController):
        assert isinstance(await controller.get(request()), System)
        assert isinstance(await controller.get_proxy(), SystemProxy)
        assert isinstance(await controller.get_settings(), SystemSettings)
        assert isinstance(await controller.get_dependencies(), SystemDependencies)
        assert isinstance(await controller.get_storage(), SystemStorage)


class TestOverviewAndTransactionsHandlers(StorageTestFixtureMixin):
    async def test_return_models(self, sql_storage):
        overview = OverviewController(storage=sql_storage)
        transactions = TransactionsController(storage=sql_storage)
        transaction = await self.create_transaction(sql_storage)

        assert isinstance(await overview.get_overview_data(request()), Overview)
        assert isinstance(await overview.get_summary_data(request()), OverviewSummary)
        assert isinstance(await transactions.list(request()), TransactionList)
        assert isinstance(await transactions.filters(request()), TransactionFilters)
        assert isinstance(await transactions.get(request(), transaction.id), Transaction)
        assert isinstance(
            await transactions.set_user_flag(request("PUT"), transaction.id, "favorite"), TransactionFlagUpdate
        )


@pytest.mark.parametrize("count, period", [(23, "day"), (24, "hour"), (1440, "min"), (86400, "sec")])
async def test_the_summary_states_its_rate_per_period(count, period):
    bucket = {"datetime": datetime.now(UTC), "count": count, "errors": 0, "meanTpdex": None}
    storage = Mock(transactions_grouped_by_time_bucket=AsyncMock(return_value=[bucket]))

    summary = await OverviewController(storage=storage).get_summary_data(request())

    assert summary.transactions.period == period


@pytest.mark.parametrize("series", ["transactions", "errors"])
def test_only_the_scores_of_the_summary_may_be_null(series):
    point = {"datetime": datetime(2026, 1, 1, tzinfo=UTC), "value": None}
    rate = {"rate": Decimal("0"), "period": "day", "data": []}
    body = {"tpdex": {"mean": None, "data": [point]}, "transactions": rate, "errors": rate}

    OverviewSummary.model_validate(body)
    with pytest.raises(ValidationError, match="Input should be a valid integer"):
        OverviewSummary.model_validate({**body, series: {**rate, "data": [point]}})


def test_the_error_envelope_is_the_model():
    response = api_error(404, "Nope.")

    assert ApiError.model_validate_json(response.body) == ApiError(status=404, code="not_found", message="Nope.")


@pytest.mark.parametrize(
    "model",
    [System, SystemProxy, SystemStorage, Overview, OverviewSummary, TransactionList, TransactionFilters, ApiError],
)
def test_a_key_the_model_does_not_declare_is_refused_rather_than_dropped(model):
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        model.model_validate({"undeclared": 1})


def test_a_number_keeps_its_type_and_no_score_is_null():
    bucket = {"datetime": datetime(2026, 1, 1, tzinfo=UTC), "count": 1, "errors": 0, "cached": 0, "partial": False}
    base = {
        "errors": {"count": 0, "rate": 0},
        "count": 0,
        "meanDuration": 0,
        "meanTpdex": 100,
        "timeRange": "24h",
        "sampling": {"rate": 1},
    }

    buckets = [{**bucket, "meanDuration": 1.0, "meanTpdex": value} for value in (87.0, 87, None)]

    body = json.loads(serialize(Overview.model_validate({"transactions": buckets, **base})))

    assert [repr(item["meanTpdex"]) for item in body["transactions"]] == ["87.0", "87", "None"]
    assert repr((body["meanDuration"], body["errors"]["rate"], body["sampling"]["rate"])) == "(0, 0, 1)"
    assert "dropped" not in body["transactions"][0]


def test_the_error_envelope_is_validated_against_its_model():
    with pytest.raises(ValidationError):
        api_error(404, message=None)
