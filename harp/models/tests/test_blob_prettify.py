import time

import pytest

from harp.models.blobs import MAX_PRETTIFY_DEPTH, MAX_PRETTIFY_SIZE, Blob


def _json_blob(data: bytes) -> Blob:
    return Blob.from_data(data, content_type="application/json")


def _nested(depth: int) -> bytes:
    return b"[" * depth + b"]" * depth


def test_ordinary_body_is_indented_by_two():
    assert _json_blob(b'{"a":[1,{"b":"caf\xc3\xa9"}]}').prettify() == (
        b'{\n  "a": [\n    1,\n    {\n      "b": "caf\xc3\xa9"\n    }\n  ]\n}'
    )


def test_nesting_at_the_cap_is_still_indented():
    assert _json_blob(_nested(MAX_PRETTIFY_DEPTH)).prettify().count(b"\n") > MAX_PRETTIFY_DEPTH


def test_nesting_above_the_cap_is_refused_like_an_undecodable_body():
    with pytest.raises(ValueError):
        _json_blob(_nested(MAX_PRETTIFY_DEPTH + 1)).prettify()


def test_brackets_inside_strings_do_not_count_as_nesting():
    body = b'{"a":"' + b"[" * (MAX_PRETTIFY_DEPTH * 10) + b'\\"' + b"]" * (MAX_PRETTIFY_DEPTH * 10) + b'"}'
    assert _json_blob(body).prettify().startswith(b'{\n  "a": "[[[')


def test_body_above_the_size_cap_is_refused():
    body = b'["' + b"a" * MAX_PRETTIFY_SIZE + b'"]'
    with pytest.raises(ValueError):
        _json_blob(body).prettify()


@pytest.mark.parametrize("depth", [100_000, 1_000_000])
def test_hostile_nesting_is_refused_fast_whatever_the_stack(depth):
    blob = _json_blob(_nested(depth))
    started = time.monotonic()
    with pytest.raises(ValueError):
        blob.prettify()
    assert time.monotonic() - started < 2
