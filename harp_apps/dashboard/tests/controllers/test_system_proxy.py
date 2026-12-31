import json
from unittest.mock import ANY


from harp.http import HttpRequest
from harp.views.json import serialize
from harp.utils.testing.databases import parametrize_with_database_urls
from harp_apps.dashboard.controllers.system import SystemController
from harp_apps.dashboard.tests._mixins import SystemControllerTestFixtureMixin, as_json, parametrize_with_settings

PROXY_SETTINGS = {
    "applications": ["proxy", "http_client"],
    "proxy": {
        "endpoints": [
            {"name": "api", "port": 4000, "url": "http://example.com"},
        ],
    },
}


class TestSystemControllerProxy(SystemControllerTestFixtureMixin):
    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    async def test_get_proxy_without_config(self, controller: SystemController):
        response = as_json(await controller.get_proxy())
        assert response == {"endpoints": []}

    @parametrize_with_settings(PROXY_SETTINGS)
    @parametrize_with_database_urls("sqlite")
    async def test_get_proxy(self, controller: SystemController):
        response = as_json(await controller.get_proxy())
        assert response == {
            "endpoints": [
                {
                    "remote": {
                        "current_pool": ["http://example.com/"],
                        "current_pool_name": "default",
                        "endpoints": [
                            {
                                "failure_reasons": None,
                                "settings": {
                                    "liveness": {"type": "inherit"},
                                    "pools": ["default"],
                                    "url": "http://example.com/",
                                },
                                "status": 0,
                            }
                        ],
                        "probe": None,
                        "settings": {
                            "break_on": ["network_error", "unhandled_exception"],
                            "check_after": 10.0,
                            "min_pool_size": 1,
                        },
                    },
                    "settings": {
                        "name": "api",
                        "description": None,
                        "port": 4000,
                    },
                }
            ]
        }

    @parametrize_with_settings(PROXY_SETTINGS)
    @parametrize_with_database_urls("sqlite")
    async def test_put_proxy(self, controller: SystemController):
        response = await controller.put_proxy(HttpRequest())
        assert response.status == 400

        response = await controller.put_proxy(
            HttpRequest(
                body=serialize(
                    {
                        "endpoint": "not-an-api",
                        "action": "up",
                        "index": 0,
                    }
                )
            )
        )
        assert response.status == 404

        response = await controller.put_proxy(
            HttpRequest(
                body=serialize(
                    {
                        "endpoint": "api",
                        "action": "up",
                        "index": 5,
                    }
                )
            )
        )
        assert response.status == 404

        response = as_json(
            await controller.put_proxy(
                HttpRequest(
                    body=serialize(
                        {
                            "endpoint": "api",
                            "action": "up",
                            "index": 0,
                        }
                    )
                )
            )
        )
        assert response == {
            "endpoints": [
                {
                    "remote": {
                        "current_pool": ["http://example.com/"],
                        "current_pool_name": "default",
                        "endpoints": [
                            {
                                "failure_reasons": None,
                                "settings": ANY,
                                "status": 1,
                            }
                        ],
                        "probe": None,
                        "settings": ANY,
                    },
                    "settings": ANY,
                }
            ]
        }

    @parametrize_with_settings(
        {
            "applications": ["proxy", "http_client"],
            "proxy": {
                "endpoints": [
                    {"name": "custom", "port": 4000, "controller": "harp.controllers.RoutingController"},
                ],
            },
        }
    )
    @parametrize_with_database_urls("sqlite")
    async def test_put_proxy_on_an_endpoint_without_remote(self, controller: SystemController):
        response = await controller.put_proxy(
            HttpRequest(body=serialize({"endpoint": "custom", "action": "down", "index": 0}))
        )

        assert response.status == 404
        assert json.loads(response.body) == {
            "status": 404,
            "code": "not_found",
            "message": "Endpoint has no remote: custom",
        }
