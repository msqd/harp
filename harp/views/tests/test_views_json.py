from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, HttpUrl

from harp.views.json import serialize


def test_decimal_serialization():
    decimal = Decimal("3.14")
    assert serialize(decimal) == b'"3.14"'


def test_url_serialization():
    url = HttpUrl("https://example.com")
    assert serialize(url) == b'"https://example.com/"'


class _Unserializable:
    def __repr__(self):
        return "SECRET-REPR"


async def _serialize_failure_body(monkeypatch, debug):
    import json as stdlib_json

    import harp
    from harp.asgi.events import ViewEvent
    from harp.http import HttpRequest
    from harp.views.json import json, on_json_response

    monkeypatch.setattr(harp, "DEBUG", debug)
    event = ViewEvent(HttpRequest.__new__(HttpRequest), json({"foo": _Unserializable()}))
    await on_json_response(event)
    assert event.response.status == 500
    return stdlib_json.loads(event.response.body)


async def test_serialization_error_is_generic_without_debug(monkeypatch):
    body = await _serialize_failure_body(monkeypatch, debug=False)
    assert body == {"error": "Cannot serialize response to json.", "type": "TypeError"}


async def test_serialization_error_logs_traceback_without_debug(monkeypatch):
    from structlog.testing import capture_logs

    with capture_logs() as logs:
        await _serialize_failure_body(monkeypatch, debug=False)
    assert any(entry.get("exc_info") for entry in logs)


async def test_serialization_error_is_detailed_with_debug(monkeypatch):
    body = await _serialize_failure_body(monkeypatch, debug=True)
    assert "Traceback" in body["traceback"]
    assert "SECRET-REPR" in body["value"]


def _circular():
    value = {}
    value["self"] = value
    return value


async def _failure_response(monkeypatch, value):
    import harp
    from harp.asgi.events import ViewEvent
    from harp.http import HttpRequest
    from harp.views.json import json, on_json_response

    monkeypatch.setattr(harp, "DEBUG", False)
    event = ViewEvent(HttpRequest.__new__(HttpRequest), json(value))
    await on_json_response(event)
    return event.response


async def test_circular_structure_answers_a_json_500(monkeypatch):
    response = await _failure_response(monkeypatch, _circular())
    assert response.status == 500
    assert b"Cannot serialize response to json." in response.body


async def test_lone_surrogate_answers_a_json_500(monkeypatch):
    response = await _failure_response(monkeypatch, {"a": "\ud800"})
    assert response.status == 500


class _Inner(BaseModel):
    rate: Decimal
    at: datetime


class _Outer(BaseModel):
    inner: _Inner
    ratio: float
    absent: str = Field(None, exclude_if=lambda value: value is None)


def test_models_follow_the_serialization_rules_of_plain_data():
    model = _Outer(inner=_Inner(rate=Decimal("1.50"), at=datetime(2026, 1, 1)), ratio=float("nan"))

    assert serialize(model) == b'{"inner":{"rate":"1.50","at":"2026-01-01T00:00:00+00:00"},"ratio":null}'


async def test_a_returned_model_is_a_json_response():
    from harp.asgi.events import ViewEvent
    from harp.http import HttpRequest
    from harp.views.json import on_json_response

    event = ViewEvent(HttpRequest.__new__(HttpRequest), _Outer(inner=_Inner(rate=1, at=datetime(2026, 1, 1)), ratio=1))
    await on_json_response(event)

    assert event.response.status == 200
    assert event.response.headers["content-type"] == "application/json"
    assert event.response.body.startswith(b'{"inner":')
