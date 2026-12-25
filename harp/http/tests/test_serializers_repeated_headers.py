"""A response header sent on several lines is recorded, and redacted, on every line."""

from multidict import CIMultiDict

from harp.http import HttpResponse
from harp.http.serializers import HttpResponseSerializer
from harp.models.redaction import REDACTED, HeaderNames, Redaction

RESPONSE_HEADERS = [("Set-Cookie", "session=1"), ("Vary", "Origin"), ("set-cookie", "csrf=2"), ("Vary", "Accept")]


def test_every_line_is_recorded_and_redacted():
    response = HttpResponse(b"", headers=CIMultiDict(RESPONSE_HEADERS))
    redaction = Redaction(headers=HeaderNames({"set-cookie"}), query=set())

    assert HttpResponseSerializer(response, redaction).headers.split("\n") == [
        f"Set-Cookie: {REDACTED}",
        "Vary: Origin",
        f"set-cookie: {REDACTED}",
        "Vary: Accept",
    ]
