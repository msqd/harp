import httpx
import pytest
from prometheus_client import REGISTRY

from harp.http import HttpRequest
from harp_apps.metrics.constants import CONTROLLER_EXCEPTIONS, CONTROLLER_REQUESTS, REMOTE_EXCEPTIONS, REMOTE_REQUESTS
from harp_apps.metrics.decorators import decorate_http_client_send, decorate_proxy_controller


def sample(metric: str, **labels):
    return REGISTRY.get_sample_value(metric, labels)


def series_count(metric) -> int:
    return len(metric.collect()[0].samples)


async def test_controller_records_requests_and_responses():
    async def controller(request):
        return type("Response", (), {"status": 201})()

    wrapped = decorate_proxy_controller(controller, name="ctl-ok", port=1111)
    labels = dict(name="ctl-ok", port="1111", method="GET")

    await wrapped(HttpRequest(method="GET", path="/x"))

    assert sample("harp_controller_requests_total", **labels) == 1
    assert sample("harp_controller_responses_total", **labels, status="201") == 1
    assert sample("harp_controller_requests_in_progress", **labels) == 0


async def test_controller_exceptions_have_bounded_labels():
    async def controller(request):
        raise ValueError("boom")

    wrapped = decorate_proxy_controller(controller, name="ctl-bounded", port=2222)
    before = series_count(CONTROLLER_EXCEPTIONS)

    for i in range(20):
        with pytest.raises(ValueError):
            await wrapped(HttpRequest(method="GET", path=f"/p{i}", query={"q": str(i)}))

    assert series_count(CONTROLLER_EXCEPTIONS) == before + 2  # the _total and _created samples of one series
    assert (
        sample(
            "harp_controller_exceptions_total", name="ctl-bounded", port="2222", method="GET", exception="ValueError"
        )
        == 20
    )


async def test_remote_exceptions_have_bounded_labels():
    async def send(request, *args, **kwargs):
        raise httpx.ConnectError("down")

    wrapped = decorate_http_client_send(send)
    before = series_count(REMOTE_EXCEPTIONS)

    for i in range(20):
        with pytest.raises(httpx.ConnectError):
            await wrapped(httpx.Request("GET", f"http://example.com/p{i}?token={i}"))

    assert series_count(REMOTE_EXCEPTIONS) == before + 2
    assert sample("harp_remote_exceptions_total", name="-", method="GET", exception="ConnectError") == 20


async def test_remote_records_responses():
    async def send(request, *args, **kwargs):
        return httpx.Response(204)

    wrapped = decorate_http_client_send(send)
    await wrapped(httpx.Request("POST", "http://example.com/", extensions={"harp": {"endpoint": "ep-ok"}}))

    assert sample("harp_remote_responses_total", name="ep-ok", method="POST", status="204") == 1
    assert sample("harp_remote_requests_in_progress", name="ep-ok", method="POST") == 0


async def test_exceptions_keep_their_cause():
    async def controller(request):
        raise ValueError("boom") from KeyError("root")

    wrapped = decorate_proxy_controller(controller, name="ctl-cause", port=3333)

    with pytest.raises(ValueError) as caught:
        await wrapped(HttpRequest(method="GET", path="/x"))

    assert isinstance(caught.value.__cause__, KeyError)


async def test_controller_method_label_is_bounded():
    async def controller(request):
        return type("Response", (), {"status": 200})()

    wrapped = decorate_proxy_controller(controller, name="ctl-method", port=4444)
    before = series_count(CONTROLLER_REQUESTS)

    for i in range(20):
        await wrapped(HttpRequest(method=f"CUSTOM{i}", path="/x"))
    await wrapped(HttpRequest(method="PATCH", path="/x"))

    assert series_count(CONTROLLER_REQUESTS) == before + 2 * 2  # "other" and "PATCH": _total and _created each
    assert sample("harp_controller_requests_total", name="ctl-method", port="4444", method="other") == 20
    assert sample("harp_controller_requests_total", name="ctl-method", port="4444", method="PATCH") == 1


async def test_remote_method_label_is_bounded():
    async def send(request, *args, **kwargs):
        return httpx.Response(200)

    wrapped = decorate_http_client_send(send)
    before = series_count(REMOTE_REQUESTS)

    for i in range(20):
        await wrapped(httpx.Request(f"CUSTOM{i}", "http://example.com/", extensions={"harp": {"endpoint": "ep-m"}}))
    await wrapped(httpx.Request("DELETE", "http://example.com/", extensions={"harp": {"endpoint": "ep-m"}}))

    assert series_count(REMOTE_REQUESTS) == before + 2 * 2
    assert sample("harp_remote_requests_total", name="ep-m", method="other") == 20
    assert sample("harp_remote_requests_total", name="ep-m", method="DELETE") == 1
