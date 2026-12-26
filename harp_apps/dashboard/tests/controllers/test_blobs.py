import time

import pytest

from harp.utils.testing.communicators import ASGICommunicator
from harp.utils.testing.databases import parametrize_with_database_urls
from harp.utils.testing.mixins import ControllerThroughASGIFixtureMixin
from harp_apps.dashboard.controllers.blobs import BlobsController
from harp_apps.storage.models import Blob
from harp_apps.storage.types import IBlobStorage
from harp_apps.storage.utils.testing.mixins import StorageTestFixtureMixin


class BlobsControllerTestFixtureMixin:
    @pytest.fixture
    async def controller(self, blob_storage):
        return BlobsController(storage=blob_storage, handle_errors=False)


class TestBlobsController(
    BlobsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
):
    async def test_get_not_found(self, controller):
        response = await controller.get("not-a-blob")
        assert response.status == 404
        assert response.content_type == "text/plain"

    async def test_get_existing(self, controller, blob_storage: IBlobStorage):
        await blob_storage.put(Blob(id="blob-1", data=b"hello"))

        response = await controller.get("blob-1")
        assert response.status == 200
        assert response.content_type == "application/octet-stream"
        # not "immutable": a blob is prettified when served, so an upgrade can change what its id answers
        assert response.headers["cache-control"] == "private, max-age=3600"

        response = await controller.get("blob-2")
        assert response.status == 404
        assert response.content_type == "text/plain"
        assert "cache-control" not in response.headers

    @pytest.mark.parametrize(
        "content_type, data",
        [
            ("text/html", b"<script>alert(document.domain)</script>"),
            ("image/svg+xml", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'),
            ("application/json", b'{"a": 1}'),
            (None, b"\x00\x01"),
        ],
    )
    async def test_get_is_never_rendered_as_a_document(
        self, controller, blob_storage: IBlobStorage, content_type, data
    ):
        await blob_storage.put(Blob(id="blob-1", data=data, content_type=content_type))

        response = await controller.get("blob-1")

        assert response.status == 200
        assert response.headers["content-disposition"] == "attachment"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["content-security-policy"] == "sandbox; default-src 'none'"


class TestBlobsControllerThroughASGI(
    BlobsControllerTestFixtureMixin,
    StorageTestFixtureMixin,
    ControllerThroughASGIFixtureMixin,
):
    async def test_get_not_found(self, client: ASGICommunicator):
        response = await client.http_get("/api/blobs/not-a-blob")

        assert response["status"] == 404
        assert response["headers"] == ((b"content-type", b"text/plain"),)

    @parametrize_with_database_urls("sqlite", "postgresql")
    async def test_get_with_nul_byte_in_id_is_not_found(self, client: ASGICommunicator, blob_storage: IBlobStorage):
        await blob_storage.put(Blob(id="ab", data=b"hello"))

        response = await client.http_get("/api/blobs/a%00b")

        assert response["status"] == 404


class TestBlobsControllerHostileJson(BlobsControllerTestFixtureMixin, StorageTestFixtureMixin):
    async def test_deeply_nested_json_is_served_raw(self, controller, blob_storage: IBlobStorage):
        data = b"[" * 100_000 + b"]" * 100_000
        await blob_storage.put(Blob(id="deep", data=data, content_type="application/json"))

        started = time.monotonic()
        response = await controller.get("deep")

        assert time.monotonic() - started < 2
        assert response.status == 200
        assert response.body == data

    async def test_prettify_runs_off_the_event_loop(self, controller, blob_storage: IBlobStorage, monkeypatch):
        import threading

        from harp.models import blobs

        threads = []
        original = blobs.Blob.prettify

        def spy(self):
            threads.append(threading.get_ident())
            return original(self)

        monkeypatch.setattr(blobs.Blob, "prettify", spy)
        await blob_storage.put(Blob(id="j", data=b'{"a":1}', content_type="application/json"))

        await controller.get("j")

        assert threads and threads[0] != threading.get_ident()
