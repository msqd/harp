"""Request body bytes held in memory are bounded process-wide: over budget, a request is answered 503 at once (#2006)."""

import asyncio

import httpx
import pytest
import respx
from httpx import AsyncByteStream
from pydantic import ValidationError

from harp.config import ConfigurationBuilder
from harp.http import ClientDisconnected, HttpRequest, HttpResponse
from harp_apps.proxy.budget import RequestBodyBudget
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.events import EVENT_FILTER_PROXY_REQUEST, EVENT_TRANSACTION_ENDED, EVENT_TRANSACTION_MESSAGE
from harp_apps.proxy.settings import ProxySettings
from harp_apps.proxy.settings.remote import Remote
from harp_apps.storage.constants import OVER_BUDGET_REQUEST_BODY

BASE_URL = "http://example.com"


class NoDispatcher:
    async def adispatch(self, event_id, event=None):
        return event


class Recorder:
    """Reads the request body when it is dispatched, as the storage does, and keeps the ended transactions."""

    def __init__(self):
        self.ended = []
        self.reads_bodies = True

    async def adispatch(self, event_id, event=None):
        if self.reads_bodies and event_id == EVENT_TRANSACTION_MESSAGE and event.message.kind == "request":
            await event.message.aread()
        if event_id == EVENT_TRANSACTION_ENDED:
            self.ended.append(event.transaction)
        return event


class FilterRequest:
    """Reads the request body in the request filter (as a rule may), then runs ``then`` on the filter event."""

    def __init__(self, then):
        self.then = then

    async def adispatch(self, event_id, event=None):
        if event_id == EVENT_FILTER_PROXY_REQUEST:
            await event.request.aread()
            self.then(event)
        return event


class SpyStream(AsyncByteStream):
    """Yields its chunks, waiting for ``gate`` (when given) before the last one, and raising ``error`` (when given)
    after them."""

    def __init__(self, *chunks, gate: asyncio.Event | None = None, error: Exception | None = None):
        self.chunks = chunks
        self.gate = gate
        self.error = error
        self.read = []

    async def __aiter__(self):
        for i, chunk in enumerate(self.chunks):
            if self.gate is not None and i == len(self.chunks) - 1:
                await self.gate.wait()
            self.read.append(chunk)
            yield chunk
        if self.error is not None:
            raise self.error


def create_controller(budget, **kwargs):
    remote = Remote.from_settings_dict({"endpoints": [{"url": BASE_URL}]})
    return HttpProxyController(
        remote,
        http_client=httpx.AsyncClient(),
        dispatcher=kwargs.pop("dispatcher", NoDispatcher()),
        name="api",
        request_body_budget=budget,
        **kwargs,
    )


def post(stream, **headers):
    request = HttpRequest(method="POST", headers=headers)
    request.stream = stream
    return request


def assert_over_budget(response):
    assert response.status == 503
    assert response.headers["retry-after"] == "1"
    assert response.headers["connection"] == "close"


@respx.mock
async def test_chunked_body_crossing_the_free_budget_is_503_mid_stream_and_released():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100)
    assert budget.charge(50)  # held by another request in flight
    stream = SpyStream(b"x" * 15, b"y" * 15, b"never read")

    response = await create_controller(budget)(post(stream))

    assert_over_budget(response)
    assert stream.read == [b"x" * 15, b"y" * 15]
    assert not route.called
    assert budget.used == 50


@respx.mock
async def test_declared_length_above_the_free_budget_is_503_before_the_body_is_read_and_reserves_nothing():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100)
    assert budget.charge(50)  # held by another request in flight
    stream = SpyStream(b"x")

    response = await create_controller(budget)(post(stream, **{"Content-Length": "26"}))

    assert_over_budget(response)
    assert stream.read == []
    assert not route.called
    assert budget.used == 50


def assert_too_large(response):
    assert response.status == 413
    assert "retry-after" not in response.headers
    assert response.headers["connection"] == "close"


@respx.mock
async def test_declared_length_whose_copies_exceed_the_whole_budget_is_413_before_the_body_is_read():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100)
    stream = SpyStream(b"x")

    response = await create_controller(budget)(post(stream, **{"Content-Length": "51"}))

    assert_too_large(response)
    assert stream.read == []
    assert not route.called
    assert budget.used == 0


@respx.mock
async def test_chunked_body_whose_copies_exceed_the_whole_budget_is_413_mid_stream_and_released():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100)
    stream = SpyStream(b"x" * 30, b"y" * 30, b"never read")

    response = await create_controller(budget)(post(stream))

    assert_too_large(response)
    assert stream.read == [b"x" * 30, b"y" * 30]
    assert not route.called
    assert budget.used == 0


@respx.mock
async def test_a_body_is_charged_for_its_copies_while_in_flight_and_released_once_answered():
    budget = RequestBodyBudget(100)
    held = []

    def upstream(request):
        held.append(budget.used)
        return httpx.Response(200)

    route = respx.post(BASE_URL).mock(side_effect=upstream)

    response = await create_controller(budget)(post(SpyStream(b"x" * 25, b"y" * 25), **{"Content-Length": "50"}))

    assert response.status == 200
    assert route.called
    assert held == [100]
    assert budget.used == 0


@respx.mock
async def test_concurrent_requests_share_the_budget_and_the_one_over_it_is_refused_at_once():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100)
    controller = create_controller(budget)
    gate = asyncio.Event()
    held = SpyStream(b"x" * 30, b"y" * 10, gate=gate)
    first = asyncio.create_task(controller(post(held)))
    for _ in range(100):  # until the first chunk is in
        await asyncio.sleep(0)
    assert held.read == [b"x" * 30]
    assert budget.used == 60

    chunked = await controller(post(SpyStream(b"z" * 30)))
    declared = SpyStream(b"z" * 30)
    early = await controller(post(declared, **{"Content-Length": "30"}))

    assert_over_budget(chunked)
    assert_over_budget(early)
    assert declared.read == []
    assert budget.used == 60
    gate.set()
    assert (await first).status == 200
    assert route.call_count == 1
    assert budget.used == 0
    assert (await controller(post(SpyStream(b"z" * 30)))).status == 200


async def test_the_body_read_by_the_recording_is_charged_and_its_transaction_marked():
    recorder = Recorder()
    budget = RequestBodyBudget(100)
    assert budget.charge(50)  # held by another request in flight

    response = await create_controller(budget, dispatcher=recorder)(post(SpyStream(b"x" * 15, b"y" * 15)))

    assert_over_budget(response)
    assert OVER_BUDGET_REQUEST_BODY in recorder.ended[0].markers
    assert budget.used == 50


async def test_a_body_refused_mid_read_by_the_controller_marks_its_transaction():
    recorder = Recorder()
    recorder.reads_bodies = False
    budget = RequestBodyBudget(100)
    assert budget.charge(50)  # held by another request in flight

    response = await create_controller(budget, dispatcher=recorder)(post(SpyStream(b"x" * 15, b"y" * 15)))

    assert_over_budget(response)
    assert OVER_BUDGET_REQUEST_BODY in recorder.ended[0].markers


def test_the_budget_is_128mib_by_default_and_takes_a_size_with_its_unit():
    assert ProxySettings().request_body_budget == 128 * 1024 * 1024
    assert ProxySettings(request_body_budget="1GiB", max_request_body_size=None).request_body_budget == 1024**3


def test_a_cap_whose_body_copies_do_not_fit_in_the_budget_is_refused():
    assert ProxySettings(request_body_budget="64MiB", max_request_body_size="32MiB")
    with pytest.raises(ValidationError, match="request_body_budget"):
        ProxySettings(request_body_budget="64MiB", max_request_body_size="33MiB")


def test_an_endpoint_cap_whose_body_copies_do_not_fit_in_the_budget_is_refused():
    endpoint = {"name": "a", "port": 4000, "url": "http://x", "max_request_body_size": "65MiB"}
    with pytest.raises(ValidationError, match="request_body_budget"):
        ProxySettings(endpoints=[endpoint])


def test_no_cap_is_allowed_whatever_the_budget():
    assert ProxySettings(max_request_body_size=None, request_body_budget="1MiB")


async def test_every_endpoint_of_the_process_draws_on_one_budget():
    builder = ConfigurationBuilder({"applications": ["http_client", "proxy"]}, use_default_applications=False)
    builder.add_values(
        {
            "proxy": {
                "request_body_budget": "64MiB",
                "endpoints": [
                    {"name": "a", "port": 4001, "url": "http://a"},
                    {"name": "b", "port": 4002, "url": "http://b"},
                ],
            }
        }
    )
    system = await builder.abuild_system(validate_dependencies=False)
    try:
        a = system.provider.get("proxy.controllers.a_controller")
        b = system.provider.get("proxy.controllers.b_controller")

        assert a.request_body_budget is b.request_body_budget
        assert a.request_body_budget.limit == 64 * 1024 * 1024
        assert a.max_request_body_size == 32 * 1024 * 1024
    finally:
        await system.dispose()


# Every way out of the controller gives the charge back.


@respx.mock
async def test_released_on_request_timeout():
    budget = RequestBodyBudget(100)
    stream = SpyStream(b"x" * 10, b"never sent", gate=asyncio.Event())

    response = await create_controller(budget, client_read_timeout=0.05, min_request_body_rate=0)(post(stream))

    assert response.status == 408
    assert stream.read == [b"x" * 10]
    assert budget.used == 0


@respx.mock
async def test_released_on_body_over_the_cap():
    budget = RequestBodyBudget(100)
    stream = SpyStream(b"x" * 6, b"y" * 6)

    response = await create_controller(budget, max_request_body_size=10)(post(stream))

    assert response.status == 413
    assert stream.read == [b"x" * 6, b"y" * 6]
    assert budget.used == 0


@respx.mock
async def test_released_on_client_disconnect():
    budget = RequestBodyBudget(100)
    stream = SpyStream(b"x" * 10, error=ClientDisconnected())

    response = await create_controller(budget)(post(stream))

    assert response.status == 400
    assert budget.used == 0


@respx.mock
async def test_released_on_rule_exception():
    budget = RequestBodyBudget(100)

    def fail(event):
        raise RuntimeError("rule failed")

    with pytest.raises(RuntimeError):
        await create_controller(budget, dispatcher=FilterRequest(fail))(post(SpyStream(b"x" * 10)))

    assert budget.used == 0


@respx.mock
async def test_released_on_filter_short_circuit():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100)

    def answer(event):
        assert budget.used == 20
        event.set_response(HttpResponse(b"from a rule", status=202))

    response = await create_controller(budget, dispatcher=FilterRequest(answer))(post(SpyStream(b"x" * 10)))

    assert response.status == 202
    assert not route.called
    assert budget.used == 0


@respx.mock
async def test_released_on_upstream_error():
    respx.post(BASE_URL).mock(side_effect=httpx.ConnectError("refused"))
    budget = RequestBodyBudget(100)

    response = await create_controller(budget)(post(SpyStream(b"x" * 10)))

    assert response.status >= 500
    assert budget.used == 0


@respx.mock
async def test_released_on_cancellation():
    called = asyncio.Event()

    async def hang(request):
        called.set()
        await asyncio.Event().wait()

    respx.post(BASE_URL).mock(side_effect=hang)
    budget = RequestBodyBudget(100)
    task = asyncio.create_task(create_controller(budget)(post(SpyStream(b"x" * 10))))
    await asyncio.wait_for(called.wait(), timeout=5)
    assert budget.used == 20

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert budget.used == 0
