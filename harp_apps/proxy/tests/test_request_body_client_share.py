"""One client holds at most a share of the request body budget, so it cannot leave nothing for the others (#2007)."""

import asyncio
from ipaddress import ip_network

import httpx
import pytest
import respx
from pydantic import ValidationError

from harp.http import ClientDisconnected, HttpRequest, HttpResponse
from harp_apps.proxy.budget import RequestBodyBudget
from harp_apps.proxy.settings import Proxy, ProxySettings

from .test_request_body_budget import BASE_URL, FilterRequest, SpyStream, assert_over_budget, create_controller

ALICE, BOB = "192.0.2.1", "192.0.2.2"


def post(stream, client, **headers):
    request = HttpRequest(method="POST", headers=headers, client_ipaddr=client)
    if stream is not None:
        request.stream = stream
    return request


async def hold(controller, client, *chunks):
    """Start a request from ``client`` whose body stops before its last chunk (see :func:`hold_from`)."""
    return await hold_from(controller, post(None, client), *chunks)


async def hold_from(controller, request, *chunks):
    """Start ``request`` with a body that stops before its last chunk, and wait for the others to be in.

    Returns the task and the gate letting the last chunk through."""
    gate = asyncio.Event()
    request.stream = stream = SpyStream(*chunks, gate=gate)
    task = asyncio.create_task(controller(request))
    for _ in range(100):
        await asyncio.sleep(0)
    assert stream.read == list(chunks[:-1])
    return task, gate


@respx.mock
async def test_a_client_over_its_share_is_503_while_another_client_is_admitted():
    route = respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100, client_share=25)
    controller = create_controller(budget)
    first, gate = await hold(controller, ALICE, b"x" * 10, b"")
    assert budget.used == 20

    assert_over_budget(await controller(post(SpyStream(b"y" * 10), ALICE)))
    assert (await controller(post(SpyStream(b"z" * 10), BOB))).status == 200

    assert budget.used == 20
    gate.set()
    assert (await first).status == 200
    assert route.call_count == 2
    assert budget.used == 0
    assert budget.clients == {}  # a client holding nothing is forgotten


@respx.mock
async def test_the_streams_of_one_connection_draw_on_one_share():
    respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100, client_share=25)
    controller = create_controller(budget)
    first, first_gate = await hold(controller, ALICE, b"x" * 6, b"")
    second, second_gate = await hold(controller, ALICE, b"y" * 6, b"")
    assert budget.clients == {ALICE: 24}

    assert_over_budget(await controller(post(SpyStream(b"z"), ALICE)))

    first_gate.set()
    second_gate.set()
    assert [(await first).status, (await second).status] == [200, 200]
    assert budget.clients == {}


@respx.mock
async def test_a_clients_only_body_is_held_to_the_budget_not_to_its_share():
    respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100, client_share=25)
    controller = create_controller(budget)

    assert (await controller(post(SpyStream(b"x" * 20, b"y" * 20), ALICE, **{"Content-Length": "40"}))).status == 200
    assert (await controller(post(SpyStream(b"x" * 30, b"y" * 30), ALICE))).status == 413  # never fits the budget
    assert budget.used == 0


@respx.mock
async def test_a_declared_length_over_what_is_left_of_the_share_is_503_before_the_body_is_read():
    respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100, client_share=25)
    controller = create_controller(budget)
    first, gate = await hold(controller, ALICE, b"x" * 10, b"")
    declared = SpyStream(b"y" * 3)

    assert_over_budget(await controller(post(declared, ALICE, **{"Content-Length": "3"})))

    assert declared.read == []
    gate.set()
    await first


# Who the client is: the peer, or the address a trusted proxy forwards for.

BALANCER = "10.0.0.1"


@respx.mock
async def test_behind_a_trusted_proxy_each_forwarded_client_has_its_own_share():
    respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100, client_share=25)
    controller = create_controller(budget, trusted_proxies=[ip_network("10.0.0.0/8")])
    first, gate = await hold_from(controller, post(None, BALANCER, **{"X-Forwarded-For": ALICE}), b"x" * 10, b"")

    alice = await controller(post(SpyStream(b"y" * 10), BALANCER, **{"X-Forwarded-For": f"{BOB}, {ALICE}"}))
    bob = await controller(post(SpyStream(b"z" * 10), BALANCER, **{"X-Forwarded-For": BOB}))

    assert_over_budget(alice)
    assert bob.status == 200
    gate.set()
    assert (await first).status == 200
    assert budget.clients == {}


@respx.mock
async def test_an_untrusted_peer_claiming_other_addresses_is_still_one_client():
    respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = RequestBodyBudget(100, client_share=25)
    controller = create_controller(budget, trusted_proxies=[ip_network("10.0.0.0/8")])
    first, gate = await hold_from(controller, post(None, ALICE, **{"X-Forwarded-For": "198.51.100.1"}), b"x" * 10, b"")

    assert_over_budget(await controller(post(SpyStream(b"y" * 10), ALICE, **{"X-Forwarded-For": "198.51.100.2"})))

    gate.set()
    await first


# The setting.


def test_a_client_may_hold_a_quarter_of_the_budget_by_default():
    assert ProxySettings().request_body_budget_client_share == 25
    assert Proxy(settings=ProxySettings()).request_body_budget.client_share == 32 * 1024 * 1024


@pytest.mark.parametrize("share", [0, -1, 100.5])
def test_a_share_outside_zero_to_a_hundred_percent_is_refused(share):
    with pytest.raises(ValidationError, match="request_body_budget_client_share"):
        ProxySettings(request_body_budget_client_share=share)


def test_a_share_of_a_hundred_percent_lets_one_client_hold_the_whole_budget():
    settings = ProxySettings(request_body_budget="64MiB", request_body_budget_client_share=100)

    assert Proxy(settings=settings).request_body_budget.client_share == 64 * 1024 * 1024


# Every way out of the controller gives the client's share back, and forgets the client.


def shared_budget():
    return RequestBodyBudget(100, client_share=25)


@respx.mock
async def test_share_released_on_refusal_mid_body():
    respx.post(BASE_URL).mock(return_value=httpx.Response(200))
    budget = shared_budget()
    controller = create_controller(budget)
    first, gate = await hold(controller, ALICE, b"x" * 10, b"")

    assert_over_budget(await controller(post(SpyStream(b"y" * 2, b"y" * 2), ALICE)))

    assert budget.clients == {ALICE: 20}
    gate.set()
    await first
    assert budget.clients == {}


@respx.mock
async def test_share_released_on_request_timeout():
    budget = shared_budget()
    stream = SpyStream(b"x" * 10, b"never sent", gate=asyncio.Event())

    response = await create_controller(budget, client_read_timeout=0.05, min_request_body_rate=0)(post(stream, ALICE))

    assert response.status == 408
    assert budget.clients == {}


@respx.mock
async def test_share_released_on_body_over_the_cap():
    budget = shared_budget()

    response = await create_controller(budget, max_request_body_size=10)(post(SpyStream(b"x" * 6, b"y" * 6), ALICE))

    assert response.status == 413
    assert budget.clients == {}


@respx.mock
async def test_share_released_on_client_disconnect():
    budget = shared_budget()

    response = await create_controller(budget)(post(SpyStream(b"x" * 10, error=ClientDisconnected()), ALICE))

    assert response.status == 400
    assert budget.clients == {}


@respx.mock
async def test_share_released_on_rule_exception():
    budget = shared_budget()

    def fail(event):
        raise RuntimeError("rule failed")

    with pytest.raises(RuntimeError):
        await create_controller(budget, dispatcher=FilterRequest(fail))(post(SpyStream(b"x" * 10), ALICE))

    assert budget.clients == {}


@respx.mock
async def test_share_released_on_filter_short_circuit():
    budget = shared_budget()

    def answer(event):
        assert budget.clients == {ALICE: 20}
        event.set_response(HttpResponse(b"from a rule", status=202))

    response = await create_controller(budget, dispatcher=FilterRequest(answer))(post(SpyStream(b"x" * 10), ALICE))

    assert response.status == 202
    assert budget.clients == {}


@respx.mock
async def test_share_released_on_upstream_error():
    respx.post(BASE_URL).mock(side_effect=httpx.ConnectError("refused"))
    budget = shared_budget()

    response = await create_controller(budget)(post(SpyStream(b"x" * 10), ALICE))

    assert response.status >= 500
    assert budget.clients == {}


@respx.mock
async def test_share_released_on_cancellation():
    called = asyncio.Event()

    async def hang(request):
        called.set()
        await asyncio.Event().wait()

    respx.post(BASE_URL).mock(side_effect=hang)
    budget = shared_budget()
    task = asyncio.create_task(create_controller(budget)(post(SpyStream(b"x" * 10), ALICE)))
    await asyncio.wait_for(called.wait(), timeout=5)
    assert budget.clients == {ALICE: 20}

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert budget.clients == {}
