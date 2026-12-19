"""Pins the exact bytes HARP emits as JSON, independent of the serializer behind it."""

import datetime
import uuid
from decimal import Decimal
from enum import Enum

from harp.controllers.routing import RoutingController
from harp.http import HttpRequest, HttpResponse
from harp.http.responses import JsonHttpResponse
from harp.models.blobs import Blob
from harp.views.json import serialize
from harp_apps.proxy.events import ProxyFilterEvent


class _Color(Enum):
    RED = "red"


def test_transaction_shaped_payload():
    payload = {
        "id": "01HZ",
        "started_at": datetime.datetime(2026, 12, 17, 10, 30, 5, 123456),
        "finished_at": datetime.datetime(2026, 12, 17, 10, 30, 6, tzinfo=datetime.timezone.utc),
        "day": datetime.date(2026, 12, 17),
        "tags": {"b", "a"},
        "price": Decimal("3.14"),
        "url": "https://example.com/café?q=中",
        "nothing": None,
        "ok": True,
        "ratio": 1.5,
        "items": [{"n": 1, "k": uuid.UUID("12345678-1234-5678-1234-567812345678")}],
        "by_status": {200: 3, 404: 1},
        "mixed_keys": {1.5: "f", True: "b", None: "n", datetime.date(2026, 1, 2): "d", _Color.RED: "e"},
    }
    assert serialize(payload) == (
        b'{"id":"01HZ","started_at":"2026-12-17T10:30:05.123456+00:00",'
        b'"finished_at":"2026-12-17T10:30:06+00:00","day":"2026-12-17","tags":["a","b"],'
        b'"price":"3.14","url":"https://example.com/caf\xc3\xa9?q=\xe4\xb8\xad","nothing":null,'
        b'"ok":true,"ratio":1.5,"items":[{"n":1,"k":"12345678-1234-5678-1234-567812345678"}],'
        b'"by_status":{"200":3,"404":1},'
        b'"mixed_keys":{"1.5":"f","true":"b","null":"n","2026-01-02":"d","red":"e"}}'
    )


def test_error_body():
    response = RoutingController.handle_error(object.__new__(RoutingController), RuntimeError("x"))
    assert response.body == b'{"error":"RuntimeError","status":500}'


def test_prettified_blob():
    blob = Blob.from_data(b'{"a":1,"b":[1,2],"c":"caf\xc3\xa9","d":{}}', content_type="application/json")
    assert blob.prettify() == b'{\n  "a": 1,\n  "b": [\n    1,\n    2\n  ],\n  "c": "caf\xc3\xa9",\n  "d": {}\n}'


def test_rule_returning_dict():
    event = ProxyFilterEvent("ep", request=HttpRequest.__new__(HttpRequest))
    event.update({"message": "héllo", "n": 1})
    assert isinstance(event.response, HttpResponse)
    assert event.response.body == b'{"message":"h\xc3\xa9llo","n":1}'


def _prettify(data: bytes) -> bytes:
    return Blob.from_data(data, content_type="application/json").prettify()


def test_blob_prettify_keeps_colliding_keys_apart():
    _prettify(b'{"admin":false}')
    assert _prettify(b'{"group:tkim2bobgfja6gmln7n":true}') == b'{\n  "group:tkim2bobgfja6gmln7n": true\n}'


def test_response_asdict_keeps_colliding_keys_apart():
    JsonHttpResponse({"admin": False}).asdict()
    response = JsonHttpResponse({"group:tkim2bobgfja6gmln7n": True})
    assert response.asdict() == {"group:tkim2bobgfja6gmln7n": True}


def test_non_finite_floats_are_null_values_and_keys():
    payload = {"nan": float("nan"), "inf": float("inf"), "ninf": -float("inf"), "l": [float("nan")]}
    assert serialize(payload) == b'{"nan":null,"inf":null,"ninf":null,"l":[null]}'
    assert serialize({float("inf"): 1}) == b'{"null":1}'


def test_non_finite_floats_inside_defaulted_objects_are_null():
    assert serialize({"s": {float("inf")}}) == b'{"s":[null]}'
