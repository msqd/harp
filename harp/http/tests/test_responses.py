import copy
import os
import pickle
import subprocess
import sys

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
        assert len(headers) == 1

    @pytest.mark.parametrize(["name", "expected"], [("VARY", "Origin, Accept"), ("x-one", "one")])
    def test_getone_and_popone_act_on_the_whole_name(self, name, expected):
        headers = repeated()

        assert headers.getone(name) == headers.getone(name, None) == expected
        assert headers.popone(name) == expected
        assert name not in headers
        assert headers.getone(name, "default") == headers.popone(name, "default") == "default"
        assert headers.getone(name, None) is headers.popone(name, None) is None
        with pytest.raises(KeyError):
            headers.getone(name)
        with pytest.raises(KeyError):
            headers.popone(name)

    def test_popall_gives_the_lines(self):
        headers = repeated()

        assert headers.popall("vary") == ["Origin", "Accept"]
        assert headers.multi_items() == [("X-One", "one")]

    def test_popitem_takes_a_whole_name(self):
        headers = HttpResponse(b"", headers=CIMultiDict([("X-One", "one"), ("Vary", "Origin"), ("vary", "Accept")]))
        headers = headers.headers

        name, value = headers.popitem()

        assert (name.lower(), value) == ("vary", "Origin, Accept")
        assert headers.multi_items() == [("X-One", "one")]
        headers.popitem()
        with pytest.raises(KeyError):
            headers.popitem()

    def test_items_values_keys_iteration_and_len_agree(self):
        headers = repeated()

        assert list(headers.items()) == [("Vary", "Origin, Accept"), ("X-One", "one")]
        assert list(headers.values()) == ["Origin, Accept", "one"]
        assert list(headers.keys()) == list(headers) == ["Vary", "X-One"]
        assert len(headers) == len(headers.items()) == len(headers.values()) == len(headers.keys()) == 2
        assert dict(headers) == {**headers} == dict(headers.items()) == {"Vary": "Origin, Accept", "X-One": "one"}
        assert headers.multi_items() == [("Vary", "Origin"), ("X-One", "one"), ("vary", "Accept")]

    def test_the_names_compare_whatever_their_case(self):
        headers = repeated()

        assert "VARY" in headers.keys()
        assert {name.lower() for name in headers.keys() & {"VARY", "x-none"}} == {"vary"}
        assert headers.keys() - {"VARY"} == {"X-One"}
        assert not headers.keys() - {"vary", "x-one"}

    def test_del_removes_every_line(self):
        headers = repeated()

        del headers["vary"]

        assert headers.multi_items() == [("X-One", "one")]

    def test_read_append_assign(self):
        headers = repeated()

        headers["vary"] += ", Cookie"

        assert headers["Vary"] == "Origin, Accept, Cookie"
        assert headers.getall("vary") == ["Origin, Accept, Cookie"]

    def test_update_replaces_every_line(self):
        headers = repeated()

        headers.update({"VARY": "Cookie"})

        assert headers.getall("vary") == ["Cookie"]

    def test_each_name_is_iterated_once(self):
        headers = repeated()

        assert [name.lower() for name in headers] == [name.lower() for name in headers.keys()] == ["vary", "x-one"]
        for name in headers:
            del headers[name]
        assert not headers

    def test_a_copy_reads_the_same(self):
        copies = [repeated().copy(), copy.copy(repeated()), copy.deepcopy(repeated())]
        for headers in (*copies, pickle.loads(pickle.dumps(repeated()))):
            assert headers["vary"] == "Origin, Accept"
            assert headers.multi_items() == repeated().multi_items()

    @pytest.mark.parametrize("method", ["update", "extend"])
    def test_headers_added_to_others_keep_their_lines(self, method):
        for headers in (CIMultiDict({"x-other": "1"}), HttpResponse(b"", headers={"x-other": "1"}).headers):
            getattr(headers, method)(repeated())

            assert headers.getall("vary") == ["Origin", "Accept"]
            assert headers.getall("x-other") == ["1"]

    @pytest.mark.parametrize(
        ["replacement", "lines"],
        [
            (repeated(), ["Origin", "Accept"]),
            (CIMultiDict(repeated()), ["Origin", "Accept"]),
            (dict(repeated()), ["Origin, Accept"]),
            (httpx.Headers(repeated()), ["Origin, Accept"]),
            (httpx.Headers(repeated().multi_items()), ["Origin, Accept"]),
        ],
        ids=["same", "multidict", "dict", "httpx", "httpx-lines"],
    )
    def test_headers_replaced_as_a_whole_read_the_same(self, replacement, lines):
        response = HttpResponse(b"")

        response.headers = replacement

        assert response.headers["vary"] == "Origin, Accept"
        assert response.headers.getall("vary") == lines


PURE_PYTHON = """
import asyncio, copy, pickle
from multidict import CIMultiDict, MultiDict
from harp.asgi.bridge.responses import HttpResponseAsgiBridge
from harp.http import HttpResponse
from harp.http.serializers import HttpResponseSerializer

assert MultiDict.__module__ == "multidict._multidict_py", MultiDict.__module__
lines = [("vary", "Origin"), ("x-one", "one"), ("vary", "Accept")]
response = HttpResponse(b"", headers=CIMultiDict(lines))
headers = response.headers
for same in (headers, headers.copy(), copy.deepcopy(headers), pickle.loads(pickle.dumps(headers))):
    assert same.multi_items() == lines
    assert list(same.items()) == [("vary", "Origin, Accept"), ("x-one", "one")]
    assert (len(same), list(same), same["vary"]) == (2, ["vary", "x-one"], "Origin, Accept")
assert list(CIMultiDict(headers).items()) == lines

recorded = "vary: Origin\\nx-one: one\\nvary: Accept"
assert HttpResponseSerializer(response).headers == recorded
sent = []
async def send(message):
    sent.append(message)
asyncio.run(HttpResponseAsgiBridge(response, send).send())
assert list(sent[0]["headers"]) == [(name.encode(), value.encode()) for name, value in lines]
assert HttpResponseSerializer(response).headers == recorded
assert response.headers["vary"] == "Origin, Accept"
"""


def test_the_lines_are_kept_without_the_multidict_extension():
    env = {**os.environ, "MULTIDICT_NO_EXTENSIONS": "1"}

    done = subprocess.run([sys.executable, "-c", PURE_PYTHON], env=env, capture_output=True, text=True, timeout=60)

    assert done.returncode == 0, done.stderr
