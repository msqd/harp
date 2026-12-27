import logging
from datetime import UTC, datetime
from re import escape
from unittest.mock import ANY, Mock, patch

import json
import pytest

from harp.http import HttpRequest
from harp.typedefs import GlobalSettings
from harp.utils.testing import RE
from harp.views.json import serialize
from harp.utils.testing.communicators import ASGICommunicator
from harp.utils.testing.databases import parametrize_with_blob_storages_urls, parametrize_with_database_urls
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers.system import SystemController
from harp_apps.dashboard.tests._mixins import SystemControllerTestFixtureMixin, as_json, parametrize_with_settings
from harp_apps.proxy.constants import CHECKING, DOWN, UP
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin


class TestSystemController(
    SystemControllerTestFixtureMixin,
    StorageTestFixtureMixin,
):
    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite", "postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_storage_counts_leave_out_the_dropped_metrics(self, controller: SystemController, sql_storage):
        await sql_storage.metrics.insert_values({"storage.transactions": 12})
        await sql_storage.record_dropped({datetime.now(UTC): {"bodies": 3}})

        response = as_json(await controller.get_storage())

        assert response["counts"] == {"transactions": 12}

    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_settings_empty(self, controller: SystemController):
        response = as_json(await controller.get_settings())
        assert response == {
            "applications": ["harp_apps.storage"],
            "storage": {
                "blobs": {"type": "sql"},
                "enabled": True,
                "migrate": True,
                "url": "sqlite+aiosqlite:///:memory:",
                "redis": None,
                "sampling": {"rate": 1.0, "endpoints": {}},
            },
        }

    @parametrize_with_settings({"storage": {"redis": {"url": "redis://redis.example.com:1234/42"}}})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("redis")
    async def test_get_settings_redis(self, controller: SystemController):
        response = as_json(await controller.get_settings())
        assert response == {
            "applications": ["harp_apps.storage"],
            "storage": {
                "blobs": {"type": "redis"},
                "enabled": True,
                "migrate": True,
                "url": "sqlite+aiosqlite:///:memory:",
                "redis": {"url": "redis://redis.example.com:1234/42"},
                "sampling": {"rate": 1.0, "endpoints": {}},
            },
        }

    @parametrize_with_settings({"storage": {"url": "sqlite+aiosqlite:///:memory:"}})
    @parametrize_with_database_urls("sqlite")
    async def test_get_settings_sqlalchemy(self, controller: SystemController):
        response = as_json(await controller.get_settings())
        assert response == {
            "applications": ["harp_apps.storage"],
            "storage": {
                "blobs": ANY,
                "enabled": True,
                "migrate": True,
                "url": "sqlite+aiosqlite:///:memory:",
                "redis": None,
                "sampling": {"rate": 1.0, "endpoints": {}},
            },
        }

    @parametrize_with_settings({"applications": ["storage"]})
    @parametrize_with_database_urls("postgresql")
    async def test_get_settings_sqlalchemy_secure(self, controller: SystemController):
        response = as_json(await controller.get_settings())
        assert response == {
            "applications": ["harp_apps.storage"],
            "storage": {
                "enabled": True,
                "migrate": True,
                "url": RE(r".*://test:\*\*\*@.*"),
                "blobs": ANY,
                "redis": None,
                "sampling": {"rate": 1.0, "endpoints": {}},
            },
        }

    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_lists_development_only_settings(self, controller: SystemController):
        response = await controller.get(Mock(spec=HttpRequest, extensions={}))

        (item,) = json.loads(serialize(response))["development_only_settings"]
        assert item["name"] == "storage.url"
        assert "PostgreSQL" in item["message"]

    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_lists_nothing_when_settings_are_production_grade(self, controller: SystemController):
        controller.settings = GlobalSettings({})

        response = await controller.get(Mock(spec=HttpRequest, extensions={}))

        assert json.loads(serialize(response))["development_only_settings"] == []

    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_dependencies_success(self, controller: SystemController):
        """Test that get_dependencies returns a dict of installed packages."""
        response = as_json(await controller.get_dependencies())

        assert "python" in response
        assert isinstance(response["python"], dict)
        assert len(response["python"]) > 0
        # Verify some package exists with a version
        assert any(version != "unknown" for version in response["python"].values())

    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_dependencies_handles_errors_gracefully(self, controller: SystemController):
        """Test that get_dependencies returns empty dict when dependency detection fails."""
        # Reset cache to ensure test isolation
        controller._dependencies = None

        with patch("harp_apps.dashboard.controllers.system.get_python_dependencies") as mock_get_deps:
            # Simulate a complete failure in dependency detection
            mock_get_deps.side_effect = Exception("Simulated dependency detection failure")

            response = as_json(await controller.get_dependencies())

            # Should return empty dict instead of crashing
            assert response == {"python": {}}


class TestSystemControllerThroughASGI(
    SystemControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_settings_empty(self, client: ASGICommunicator):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)
        assert response["body"] == (
            b'{"applications":["harp_apps.storage"],"storage":{"url":"sqlite+aiosqlite:///'
            b':memory:","enabled":true,"migrate":true,"blobs":{"type":"sql"},"redis":null,"sampling":{"rate":1.0,"endpoints":{}}}}'
        )

    @parametrize_with_settings(
        {"applications": ["proxy"], "proxy": {"endpoints": [], "client_read_timeout": float("inf")}}
    )
    async def test_get_settings_with_infinite_timeout_is_valid_json(self, client: ASGICommunicator):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert json.loads(response["body"])["proxy"]["client_read_timeout"] is None

    @parametrize_with_settings({})
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("redis")
    async def test_get_settings_empty_redis(self, client: ASGICommunicator):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)
        assert response["body"] == (
            b'{"applications":["harp_apps.storage"],"storage":{"url":"sqlite+aiosqlite:///'
            b':memory:","enabled":true,"migrate":true,"blobs":{"type":"redis"},"redis":null,"sampling":{"rate":1.0,"endpoints":{}}}}'
        )

    @parametrize_with_settings(
        {
            "applications": ["storage"],
            "storage": {"url": "sqlite+aiosqlite:///:memory:"},
        }
    )
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_settings_sqlalchemy(self, client: ASGICommunicator, blob_storage):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)
        assert response["body"] == (
            b'{"applications":["harp_apps.storage"],"storage":{"url":"sqlite+aiosqlite:///'
            b':memory:","enabled":true,"migrate":true,"blobs":{"type":"sql"},"redis":null,"sampling":{"rate":1.0,"endpoints":{}}}}'
        )

    @parametrize_with_settings(
        {
            "applications": ["storage"],
            "storage": {
                "url": "sqlite+aiosqlite:///:memory:",
                "blobs": {"type": "redis"},
            },
        }
    )
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("redis")
    async def test_get_settings_sqlalchemy_blobs_in_redis(self, client: ASGICommunicator):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)
        assert response["body"] == (
            b'{"applications":["harp_apps.storage"],"storage":{"url":"sqlite+aiosqlite:///'
            b':memory:","enabled":true,"migrate":true,"blobs":{"type":"redis"},"redis":null,"sampling":{"rate":1.0,"endpoints":{}}}}'
        )

    @parametrize_with_database_urls("postgresql")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_settings_sqlalchemy_secure(self, client: ASGICommunicator, blob_storage):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)
        assert json.loads(response["body"]) == {
            "applications": ["harp_apps.storage"],
            "storage": {
                "blobs": {"type": "sql"},
                "enabled": True,
                "migrate": True,
                "redis": None,
                "sampling": {"rate": 1.0, "endpoints": {}},
                "url": RE(escape("postgresql+asyncpg://test:***@") + r".*"),
            },
        }

    @parametrize_with_settings(
        {
            "applications": ["storage"],
            "storage": {
                "blobs": {"type": "redis"},
                "redis": {"url": "redis://user:password@localhost:6379/0"},
                "sampling": {"rate": 1.0, "endpoints": {}},
            },
        }
    )
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("redis")
    async def test_get_settings_sqlalchemy_blobs_in_redis_secure(self, client: ASGICommunicator, blob_storage):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert response["headers"] == ((b"content-type", b"application/json"),)
        assert response["body"] == (
            b'{"applications":["harp_apps.storage"],"storage":{"url":"sqlite+aiosqlite:///'
            b':memory:","enabled":true,"migrate":true,"blobs":{"type":"redis"},"redis":{"url":"redis://us'
            b'er:***@localhost:6379/0"},"sampling":{"rate":1.0,"endpoints":{}}}}'
        )

    @parametrize_with_settings(
        {
            "applications": ["http_client", "storage", "dashboard"],
            "storage": {"redis": {"url": "redis://:s3cret@localhost:6379/0"}},
            "dashboard": {"auth": {"type": "basic", "algorithm": "plain", "users": {"alice": "s3cretAlice"}}},
        }
    )
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_get_settings_masks_every_credential(self, client: ASGICommunicator, blob_storage):
        response = await client.http_get("/api/system/settings")

        assert response["status"] == 200
        assert b"s3cret" not in response["body"]

    @parametrize_with_settings(
        {
            "applications": ["proxy", "http_client", "storage", "dashboard"],
            "proxy": {
                "endpoints": [
                    {"name": "api", "port": 4000, "url": "http://user:p%40ss@127.0.0.1:1/"},
                    {"name": "bare", "port": 4001, "url": "http://:p%40ss@127.0.0.1:2/"},
                ],
            },
        }
    )
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_no_system_endpoint_exposes_an_endpoint_password(self, client: ASGICommunicator, blob_storage):
        bodies = {}
        for path in ("/api/system/", "/api/system/settings", "/api/system/proxy", "/api/system/storage"):
            response = await client.http_get(path)
            assert response["status"] == 200, path
            bodies[path] = response["body"]

        assert b"user:***@127.0.0.1:1" in bodies["/api/system/settings"]
        assert b":***@127.0.0.1:2" in bodies["/api/system/settings"]
        for body in bodies.values():
            assert b"p%40ss" not in body
            assert b"p@ss" not in body

    @parametrize_with_settings(
        {
            "applications": ["proxy", "http_client", "storage", "dashboard"],
            "proxy": {"endpoints": [{"name": "api", "port": 4000, "url": "http://user:secret@127.0.0.1:1/"}]},
        }
    )
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_system_endpoints_emit_no_warning_or_log_with_the_password(
        self, client: ASGICommunicator, blob_storage, caplog, recwarn
    ):
        caplog.set_level(logging.DEBUG)
        bodies = []
        for path in ("/api/system/", "/api/system/settings", "/api/system/proxy", "/api/system/storage"):
            response = await client.http_get(path)
            assert response["status"] == 200, path
            bodies.append(response["body"])

        assert b"user:***@127.0.0.1:1" in bodies[2]
        emitted = caplog.text + "\n".join(str(w.message) for w in recwarn.list)
        assert "secret" not in emitted
        assert not [str(w.message)[:300] for w in recwarn.list if "Pydantic serializer" in str(w.message)]


PROXY_SETTINGS = {
    "applications": ["proxy", "http_client", "storage", "dashboard"],
    "proxy": {"endpoints": [{"name": "api", "port": 4000, "url": "http://127.0.0.1:1/"}]},
}
REMOTE_URL = "http://127.0.0.1:1/"


async def put_proxy(client: ASGICommunicator, **data):
    return await client.http_request(
        "PUT", "/api/system/proxy", body=serialize(data), headers=[(b"content-type", b"application/json")]
    )


def remote_status(response) -> int:
    return json.loads(response["body"])["endpoints"][0]["remote"]["endpoints"][0]["status"]


class TestSystemControllerPutProxy(
    SystemControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @parametrize_with_settings(PROXY_SETTINGS)
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    @pytest.mark.parametrize(
        ("action", "previous", "expected"),
        [("up", "down", UP), ("down", "up", DOWN), ("checking", "up", CHECKING)],
    )
    async def test_put_proxy_changes_remote_status(
        self, client: ASGICommunicator, blob_storage, action, previous, expected
    ):
        await put_proxy(client, endpoint="api", index=0, action=previous)

        response = await put_proxy(client, endpoint="api", index=0, action=action)

        assert response["status"] == 200
        assert remote_status(response) == expected

    @parametrize_with_settings(PROXY_SETTINGS)
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    @pytest.mark.parametrize(
        ("data", "status", "message"),
        [
            ({"endpoint": "api", "index": 0, "action": "explode"}, 400, b"Invalid input"),
            ({"endpoint": "nope", "index": 0, "action": "up"}, 404, b"Endpoint not found: nope"),
            ({"endpoint": "api", "index": 1, "action": "up"}, 404, b"Remote endpoint not found"),
        ],
    )
    async def test_put_proxy_rejects_bad_input(self, client: ASGICommunicator, blob_storage, data, status, message):
        response = await put_proxy(client, **data)

        assert response["status"] == status
        assert message in response["body"]


CREDENTIALED_PROXY_SETTINGS = {
    "applications": ["proxy", "http_client", "storage", "dashboard"],
    "proxy": {"endpoints": [{"name": "api", "port": 4000, "url": "http://user:hunter2@127.0.0.1:1/?email=a@b.com"}]},
}


class TestSystemControllerPutProxyCredentialedRemote(
    SystemControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @parametrize_with_settings(CREDENTIALED_PROXY_SETTINGS)
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    @pytest.mark.parametrize(("action", "expected"), [("up", UP), ("down", DOWN), ("checking", CHECKING)])
    async def test_put_proxy_identifies_the_remote_by_index(
        self, client: ASGICommunicator, blob_storage, action, expected
    ):
        response = await put_proxy(client, endpoint="api", index=0, action=action)

        assert response["status"] == 200
        assert remote_status(response) == expected
        assert b"hunter2" not in response["body"]


def _with_sentry(dsn, **settings):
    return {
        "applications": ["proxy", "http_client", "storage", "dashboard", "harp_apps.contrib.sentry"],
        "sentry": {"dsn": dsn, **settings},
    }


class TestSystemControllerSentryDsn(
    SystemControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    @pytest.fixture(autouse=True)
    def no_sentry_sdk(self, monkeypatch):
        monkeypatch.setattr("harp_apps.contrib.sentry.__app__.init_sentry", lambda *args, **kwargs: None)

    @parametrize_with_settings(_with_sentry("https://fakekey:fakesecret@sentry.example.com/1"))
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_the_dsn_is_answered_without_its_secret(self, client: ASGICommunicator, blob_storage, caplog):
        caplog.set_level(logging.DEBUG)
        bodies = {}
        for path in ("/api/system/", "/api/system/settings"):
            bodies[path] = (await client.http_get(path))["body"]

        assert json.loads(bodies["/api/system/"])["sentry_dsn"] == "https://fakekey@sentry.example.com/1"
        assert b"fake" not in bodies["/api/system/settings"]
        assert "fakesecret" not in repr(bodies) + caplog.text

    @parametrize_with_settings({}, _with_sentry(None), _with_sentry(""), _with_sentry("https://fakekey@[::1]/1"))
    @parametrize_with_database_urls("sqlite")
    @parametrize_with_blob_storages_urls("sql")
    async def test_without_a_usable_dsn_the_field_is_absent(self, client: ASGICommunicator, blob_storage):
        response = await client.http_get("/api/system/")

        assert response["status"] == 200
        assert "sentry_dsn" not in json.loads(response["body"])
