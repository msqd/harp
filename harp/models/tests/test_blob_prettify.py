import time

import pytest

from harp.models.blobs import MAX_PRETTIFY_DEPTH, MAX_PRETTIFY_OUTPUT, MAX_PRETTIFY_SIZE, Blob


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


def test_unterminated_string_is_scanned_in_linear_time():
    body = b'["' + b'\\"' * 500_000 + b"[" * 1000
    started = time.monotonic()
    with pytest.raises(ValueError):
        _json_blob(body).prettify()
    assert time.monotonic() - started < 2


@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-32-le", "utf-16", "utf-32"])
def test_other_unicode_encodings_cannot_hide_nesting(encoding):
    depth = 100_000
    body = ('["\\"", ' + "[" * depth + "]" * depth + ', ""]').encode(encoding)
    started = time.monotonic()
    with pytest.raises(ValueError):
        _json_blob(body).prettify()
    assert time.monotonic() - started < 2


def test_utf8_with_byte_order_mark_is_still_indented():
    assert _json_blob(b'\xef\xbb\xbf{"a":1}').prettify() == b'{\n  "a": 1\n}'


def test_nested_body_is_refused_when_its_estimated_indented_size_exceeds_the_cap():
    # The estimate grows with the depth: a body under the cap as is can still be refused once indented.
    body = b"[" * 50 + b'"' + b"a" * 600_000 + b'"' + b"]" * 50
    assert len(body) * (2 * 50 + 1) <= MAX_PRETTIFY_OUTPUT
    with pytest.raises(ValueError):
        _json_blob(body).prettify()
