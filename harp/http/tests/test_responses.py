import copy

import httpx
import pytest
from httpx import ByteStream
from multidict import CIMultiDict

from harp.http import HttpResponse
from harp.http.responses import RedirectHttpResponse


class BaseHttpResponseTest:
    """
    Base class for testing HTTP responses.
    """

    ResponseType = HttpResponse

    def create_response(self, body, **kwargs) -> HttpResponse:
        return self.ResponseType(body, **kwargs)


class TestHttpResponseStatus(BaseHttpResponseTest):
    """
    Test status-related stuff on HTTP responses.
    """

    def test_default(self):
        response = self.create_response(body=b"")
        assert response.status == 200

    def test_custom_status(self):
        response = self.create_response(body=b"", status=404)
        assert response.status == 404


class TestHttpResponseHeaders(BaseHttpResponseTest):
    """
    Test headers-related stuff on HTTP responses.
    """

    def test_headers(self):
        response = self.create_response(
            body=b"",
            headers={
                "content-type": "application/json",
                "x-custom-header": "value",
            },
        )

        assert response.headers == {
            "content-type": "application/json",
            "x-custom-header": "value",
        }

    def test_content_type(self):
        response = self.create_response(body=b"", content_type="application/json")
        assert response.content_type == "application/json"


class TestHttpResponseBody(BaseHttpResponseTest):
    async def test_body_empty(self):
        response = self.create_response(body=b"")
        await response.aread()
        assert response.body == b""

    async def test_body_one_chunk(self):
        response = self.create_response(body=b"foobar")
        await response.aread()
        assert response.body == b"foobar"

    async def test_body_can_be_read_more_than_once(self):
        response = self.create_response(body=b"foobar")
        await response.aread()
        await response.aread()
        await response.aread()
        assert response.body == b"foobar"

    async def test_stream_can_be_accessed_before_reading_body(self):
        response = self.create_response(body=b"foobarbaz")
        assert [chunk async for chunk in response.stream] == [b"foobarbaz"]
        response.stream = ByteStream(b"foobarbaz")
        await response.aread()
        assert response.body == b"foobarbaz"

    async def test_stream_can_be_accessed_after_reading_body(self):
        response = self.create_response(body=b"foobarbaz")
        await response.aread()
        assert [chunk async for chunk in response.stream] == [b"foobarbaz"]
        assert response.body == b"foobarbaz"
        assert isinstance(response.body, bytes)
        assert isinstance(response.stream, ByteStream)


class TestHttpResponseReasonPhrase(BaseHttpResponseTest):
    """
    Test reason_phrase property on HTTP responses.
    """

    def test_reason_phrase_default_from_status(self):
        """When no reason_phrase extension is set, it should use httpx's default for the status code."""
        response = self.create_response(body=b"", status=200)
        assert response.reason_phrase == "OK"

    def test_reason_phrase_custom_status(self):
        """Different status codes should have different default reason phrases."""
        response = self.create_response(body=b"", status=404)
        assert response.reason_phrase == "Not Found"

        response = self.create_response(body=b"", status=502)
        assert response.reason_phrase == "Bad Gateway"

    def test_reason_phrase_from_bytes_extension(self):
        """When reason_phrase extension is set as bytes, it should decode it."""
        response = self.create_response(body=b"", status=502, extensions={"reason_phrase": b"Custom Gateway Error"})
        assert response.reason_phrase == "Custom Gateway Error"

    def test_reason_phrase_from_str_extension(self):
        """When reason_phrase extension is set as str, it should return it as-is."""
        response = self.create_response(body=b"", status=502, extensions={"reason_phrase": "Custom Gateway Error"})
        assert response.reason_phrase == "Custom Gateway Error"


def test_redirect_leaves_the_given_headers_untouched():
    headers = {"X-Foo": "bar"}

    response = RedirectHttpResponse("/elsewhere", headers=headers)

    assert headers == {"X-Foo": "bar"}
    assert response.headers["location"] == "/elsewhere"


def repeated() -> CIMultiDict:
    return HttpResponse(b"", headers=CIMultiDict([("Vary", "Origin"), ("X-One", "one"), ("vary", "Accept")])).headers


class TestRepeatedResponseHeaders:
    """A header on several lines reads as one text, and is removed or replaced whole."""

    @pytest.mark.parametrize("name", ["Vary", "vary", "VARY"])
    def test_reading_joins_the_lines(self, name):
        headers = repeated()

        assert headers[name] == headers.get(name) == headers.setdefault(name, "other") == "Origin, Accept"
        assert name in headers
        assert headers.getall(name) == ["Origin", "Accept"]

    def test_reading_a_header_sent_once(self):
        headers = repeated()

        assert headers["x-one"] == headers.get("X-ONE") == headers.setdefault("x-One", "other") == "one"

    def test_an_absent_header(self):
        headers = repeated()

        assert "x-none" not in headers
        assert headers.get("x-none") is None
        assert headers.get("x-none", "default") == "default"
        assert headers.pop("x-none", None) is None
        assert headers.pop("x-none", default="default") == "default"
        with pytest.raises(KeyError):
            headers["x-none"]
        with pytest.raises(KeyError):
            headers.pop("x-none")
        with pytest.raises(KeyError):
            del headers["x-none"]
        assert headers.setdefault("x-none", "now") == headers["X-None"] == "now"

    @pytest.mark.parametrize("default", [(), (None,)], ids=["no-default", "default"])
    @pytest.mark.parametrize(["name", "expected"], [("VARY", "Origin, Accept"), ("x-one", "one")])
    def test_pop_removes_every_line(self, name, expected, default):
        headers = repeated()

        assert headers.pop(name, *default) == expected
        assert name not in headers
        assert len(headers) == 3 - len(repeated().getall(name))

    def test_popone_and_popall_give_lines(self):
        headers = repeated()

        assert headers.popone("vary") == "Origin"
        assert headers.popall("vary") == ["Accept"]

    def test_del_removes_every_line(self):
        headers = repeated()

        del headers["vary"]

        assert list(headers.items()) == [("X-One", "one")]

    def test_read_append_assign(self):
        headers = repeated()

        headers["vary"] = headers["Vary"] + ", Cookie"

        assert headers["Vary"] == "Origin, Accept, Cookie"
        assert headers.getall("vary") == ["Origin, Accept, Cookie"]

    def test_update_replaces_every_line(self):
        headers = repeated()

        headers.update({"VARY": "Cookie"})

        assert headers.getall("vary") == ["Cookie"]

    def test_each_name_is_iterated_once(self):
        headers = repeated()

        assert [name.lower() for name in headers] == [name.lower() for name in headers.keys()] == ["vary", "x-one"]
        assert "VARY" in headers.keys()
        for name in headers:
            del headers[name]
        assert not headers

    def test_a_copy_reads_the_same(self):
        for headers in (repeated().copy(), copy.copy(repeated()), copy.deepcopy(repeated())):
            assert headers["vary"] == "Origin, Accept"
            assert headers.getall("vary") == ["Origin", "Accept"]

    @pytest.mark.parametrize(
        ["replacement", "lines"],
        [
            (repeated(), ["Origin", "Accept"]),
            (CIMultiDict(repeated()), ["Origin", "Accept"]),
            (dict(repeated()), ["Origin, Accept"]),
            (httpx.Headers(list(repeated().items())), ["Origin, Accept"]),
        ],
        ids=["same", "multidict", "dict", "httpx"],
    )
    def test_headers_replaced_as_a_whole_read_the_same(self, replacement, lines):
        response = HttpResponse(b"")

        response.headers = replacement

        assert response.headers["vary"] == "Origin, Accept"
        assert response.headers.getall("vary") == lines
