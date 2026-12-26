from typing import cast
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import AsyncClient

from harp.http import HttpRequest
from harp_apps.dashboard.controllers import DashboardController
from harp_apps.dashboard.settings import DashboardSettings
from harp_apps.storage.types import IStorage

from .._mixins import no_sub_controllers


def _arguments() -> dict:
    return {
        "storage": cast(IStorage, Mock(spec=IStorage)),
        "settings": DashboardSettings(auth={"type": "none"}, devserver={"enabled": True, "port": 5173}),
        "http_client": Mock(spec=AsyncClient),
        **no_sub_controllers(),
    }


@pytest.mark.parametrize("missing", ["blobs", "overview", "system", "transactions"])
def test_every_sub_controller_is_required(missing):
    arguments = _arguments()
    del arguments[missing]

    with pytest.raises(TypeError, match=missing):
        DashboardController(**arguments)


async def test_a_failure_outside_the_api_is_left_to_the_server():
    controller = DashboardController(**_arguments())
    controller._ui_devserver_proxy_controller = AsyncMock(side_effect=ConnectionResetError("gone"))

    with pytest.raises(ConnectionResetError):
        await controller(HttpRequest(path="/index.html"), AsyncMock())
