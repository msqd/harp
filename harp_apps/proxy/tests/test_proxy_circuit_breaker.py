import asyncio

import httpx
import pytest
import respx

from harp.http import HttpRequest, HttpResponse, UpstreamDisconnected
from harp_apps.proxy.constants import CHECKING, DOWN, UP
from harp_apps.proxy.controllers import HttpProxyController
from harp_apps.proxy.settings.remote import Remote

BASE_URL = "http://example.com"


async def read_all(response: HttpResponse) -> bytes:
    return b"".join([chunk async for chunk in response.stream])


async def proxy(controller: HttpProxyController) -> HttpResponse:
    """Send a request through the controller and read the response body whole, as a client would."""
    response = await controller(HttpRequest())
    await read_all(response)
    return response


@respx.mock
@pytest.mark.parametrize("liveness_type", [None, "ignore", "naive", "inherit", "leaky"])
async def test_basic(liveness_type):
    """
    This test ensures that the controller can make a request to a remote server and return the response. It's the
    baseline asumption for all other tests. This should be true for any liveness implementation.
    """
    respx.get(BASE_URL).mock(return_value=httpx.Response(200))

    remote = Remote.from_settings_dict(
        {
            **({"liveness": {"type": liveness_type}} if liveness_type is not None else {}),
            "endpoints": [{"url": BASE_URL}],
        }
    )
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())
    response = await proxy(controller)

    assert response.status == 200
    assert remote[BASE_URL].status == UP


@respx.mock
@pytest.mark.parametrize("status", [500, 502, 503, 504])
@pytest.mark.parametrize("is_http_server_error_a_down_signal", [False, True])
async def test_break_on_5xx(status, is_http_server_error_a_down_signal):
    """
    This test ensures that the circuit breaker is triggered (opened) when a 5xx error is returned by the server, using
    the default settings. After opening, the next request should return a 503 status code.

    This requires a liveness implementation to be configured, as the default is now to "ignore".

    """
    route = respx.get(BASE_URL).mock(return_value=httpx.Response(status))

    remote = Remote.from_settings_dict(
        {
            "liveness": {"type": "naive"},
            "endpoints": [{"url": BASE_URL}],
            "break_on": (["http_5xx", "network_error"] if is_http_server_error_a_down_signal else ["network_error"]),
            "check_after": 0.05,
        }
    )
    endpoint = remote[BASE_URL]

    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    response = await proxy(controller)
    if is_http_server_error_a_down_signal:
        assert response.status == status
        assert endpoint.status == DOWN
    else:
        # not a break signal: an ordinary response, a success for the liveness
        assert response.status == status
        assert endpoint.status == UP

    response = await proxy(controller)
    if is_http_server_error_a_down_signal:
        assert response.status == 503
        assert endpoint.status == DOWN

        # the upstream heals: the URL comes back by itself, after check_after, on the next live success
        route.mock(return_value=httpx.Response(200))
        await asyncio.sleep(0.2)
        assert endpoint.status == CHECKING
        response = await proxy(controller)
        assert response.status == 200
        assert endpoint.status == UP
    else:
        # not a break signal: an ordinary response, a success for the liveness
        assert response.status == status
        assert endpoint.status == UP


@respx.mock
@pytest.mark.parametrize("status", [400, 401, 403, 404])
@pytest.mark.parametrize("is_client_error_a_down_signal", [False, True])
async def test_break_on_4xx_if_configured(status, is_client_error_a_down_signal):
    """
    This test ensures that the circuit breaker is triggered (opened) when a 4xx error is returned by the server, if and
    only if the "break_on" setting contains "http_4xx". It requires a liveness alorithm to be configured.
    """

    respx.get(BASE_URL).mock(return_value=httpx.Response(status))

    remote = Remote.from_settings_dict(
        {
            "liveness": {"type": "naive"},
            "endpoints": [{"url": BASE_URL}],
            "break_on": (["http_4xx", "network_error"] if is_client_error_a_down_signal else ["network_error"]),
        }
    )
    endpoint = remote[BASE_URL]

    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    response = await proxy(controller)
    if is_client_error_a_down_signal:
        assert response.status == status
        assert endpoint.status == DOWN
    else:
        # not a break signal: an ordinary response, a success for the liveness
        assert response.status == status
        assert endpoint.status == UP

    response = await proxy(controller)
    if is_client_error_a_down_signal:
        assert response.status == 503
        assert endpoint.status == DOWN
    else:
        # not a break signal: an ordinary response, a success for the liveness
        assert response.status == status
        assert endpoint.status == UP


@respx.mock
@pytest.mark.parametrize("status", [400, 401, 403, 404, 500, 502, 503, 504])
async def test_do_not_break_if_break_on_explicitely_set(status):
    """
    This test ensures that the circuit breaker is not triggered when configured to break on nothing. It indirectly
    ensures that the break on setting is actually used.
    """
    respx.get(BASE_URL).mock(return_value=httpx.Response(status))

    remote = Remote.from_settings_dict(
        {
            "endpoints": [{"url": BASE_URL}],
            "break_on": [],
        }
    )
    endpoint = remote[BASE_URL]

    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())
    assert endpoint.status == CHECKING

    response = await proxy(controller)
    assert response.status == status
    assert endpoint.status == UP

    response = await proxy(controller)
    assert response.status == status
    assert endpoint.status == UP


@respx.mock
@pytest.mark.parametrize(
    ["error", "error_status"],
    [
        [httpx.NetworkError("oups"), 503],
        [httpx.TimeoutException("oups"), 504],
        [httpx.RemoteProtocolError("oups"), 502],
    ],
)
async def test_break_on_network_error(error, error_status):
    """
    This test ensures that the circuit breaker is triggered (opened) when a network error is raised (a network (L4)
    error is an error happening before we're actually talking HTTP (L7)). It requires a liveness alorithm to be
    selected, as the default "ignore" algorithm won't do anything.
    """
    respx.get(BASE_URL).mock(side_effect=error)

    remote = Remote.from_settings_dict(
        {
            "liveness": {"type": "naive"},
            "endpoints": [{"url": BASE_URL}],
        }
    )
    endpoint = remote[BASE_URL]

    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    response = await proxy(controller)
    assert response.status == error_status
    assert endpoint.status == DOWN

    response = await proxy(controller)
    assert response.status == 503
    assert endpoint.status == DOWN


def _flaky_remote(**liveness):
    return Remote.from_settings_dict(
        {
            "liveness": {"type": "naive", **liveness},
            "endpoints": [{"url": BASE_URL}],
            "break_on": ["http_5xx", "network_error"],
            "check_after": 0.05,
        }
    )


@respx.mock
async def test_down_endpoint_recovers_through_live_traffic():
    route = respx.get(BASE_URL).mock(return_value=httpx.Response(500))
    remote = _flaky_remote()
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    assert (await proxy(controller)).status == 500
    assert remote[BASE_URL].status == DOWN
    assert (await proxy(controller)).status == 503

    route.mock(return_value=httpx.Response(200))
    await asyncio.sleep(0.2)
    assert remote[BASE_URL].status == CHECKING

    assert (await proxy(controller)).status == 200
    assert remote[BASE_URL].status == UP


@respx.mock
async def test_checking_to_up_honours_success_threshold():
    respx.get(BASE_URL).mock(return_value=httpx.Response(200))
    remote = _flaky_remote(success_threshold=2)
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    await proxy(controller)
    assert remote[BASE_URL].status == CHECKING
    await proxy(controller)
    assert remote[BASE_URL].status == UP


@respx.mock
async def test_upstream_that_keeps_failing_never_goes_up():
    respx.get(BASE_URL).mock(return_value=httpx.Response(500))
    remote = _flaky_remote()
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    for _ in range(3):
        await proxy(controller)
        assert remote[BASE_URL].status == DOWN
        await asyncio.sleep(0.15)
        assert remote[BASE_URL].status == CHECKING


@respx.mock
@pytest.mark.parametrize("liveness", [None, {"type": "ignore"}, {"type": "inherit"}])
async def test_ignore_liveness_down_endpoint_recovers_on_a_success(liveness):
    respx.get(BASE_URL).mock(return_value=httpx.Response(200))
    remote = Remote.from_settings_dict(
        {
            **({"liveness": liveness} if liveness is not None else {}),
            "endpoints": [{"url": BASE_URL}],
            "check_after": 0.05,
        }
    )
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    remote.set_down(BASE_URL)
    assert remote[BASE_URL].status == DOWN
    await asyncio.sleep(0.2)
    assert remote[BASE_URL].status == CHECKING

    assert (await proxy(controller)).status == 200
    assert remote[BASE_URL].status == UP


@respx.mock
async def test_ignore_liveness_leaves_an_up_endpoint_untouched():
    route = respx.get(BASE_URL).mock(return_value=httpx.Response(200))
    remote = Remote.from_settings_dict({"endpoints": [{"url": BASE_URL}], "break_on": ["http_5xx", "network_error"]})
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())
    remote.set_up(BASE_URL)

    await proxy(controller)
    assert remote[BASE_URL].status == UP

    route.mock(return_value=httpx.Response(500))
    await proxy(controller)
    assert remote[BASE_URL].status == UP


@respx.mock
async def test_live_success_counts_once_the_body_is_read():
    respx.get(BASE_URL).mock(return_value=httpx.Response(200, content=b"hello"))
    remote = _flaky_remote()
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())

    response = await controller(HttpRequest())
    assert remote[BASE_URL].status == CHECKING

    assert await read_all(response) == b"hello"
    assert remote[BASE_URL].status == UP


@respx.mock
async def test_break_on_status_counts_as_a_failure_before_the_body_is_read():
    respx.get(BASE_URL).mock(return_value=httpx.Response(503, content=b"unavailable"))
    remote = _flaky_remote()
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())
    remote.set_up(BASE_URL)

    response = await controller(HttpRequest())
    assert remote[BASE_URL].status == DOWN

    assert await read_all(response) == b"unavailable"
    assert remote[BASE_URL].status == DOWN


@respx.mock
async def test_body_failing_after_the_headers_counts_as_a_failure_only():
    """The headers were fine but the body broke: one failure, no success that would reset the failure score."""

    async def upstream_body():
        yield b"partial"
        raise httpx.ReadTimeout("too slow")

    respx.get(BASE_URL).mock(side_effect=lambda request: httpx.Response(200, content=upstream_body()))
    remote = _flaky_remote(failure_threshold=3)
    controller = HttpProxyController(remote, http_client=httpx.AsyncClient())
    remote.set_up(BASE_URL)

    for _ in range(3):
        response = await controller(HttpRequest())
        with pytest.raises(UpstreamDisconnected):
            await read_all(response)

    assert remote[BASE_URL].status == DOWN
