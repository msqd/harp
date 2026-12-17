import pytest
from decimal import Decimal

from harp.http import HttpRequest, HttpResponse
from harp_apps.proxy.events import ProxyFilterEvent


def valid_response_script(context):
    context["response"] = HttpResponse("Ok.", status=200)


def invalid_response_script(context):
    context["response"] = Decimal(200)


def none_response_script(context):
    context["response"] = None


def test_execution():
    event = ProxyFilterEvent("api", request=HttpRequest())

    event.execute_script(valid_response_script)
    assert event.response.status == 200

    with pytest.raises(ValueError):
        event.execute_script(invalid_response_script)
    assert event.response.status == 200

    event.execute_script(none_response_script)
    assert event.response is None


def test_rule_returning_a_circular_dict_answers_a_json_500():
    circular = {}
    circular["self"] = circular
    event = ProxyFilterEvent("api", request=HttpRequest())

    event.update(circular)

    assert event.response.status == 500
    assert event.response.content_type == "application/json"
    assert b"Cannot serialize response to json." in event.response.body
