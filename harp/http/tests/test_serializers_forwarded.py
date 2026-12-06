from harp.http import ForwardedHttpRequest, HttpRequest, get_serializer_for
from harp.models.redaction import REDACTED, Redaction


def _forwarded():
    return ForwardedHttpRequest(
        method="GET",
        path="/token",
        query=[("client_secret", "s3cr3t"), ("page", "2")],
        headers=[("Authorization", "Basic abc"), ("host", "up.test")],
    )


def test_forwarded_request_summary_redacts_query():
    redaction = Redaction()
    redaction.query.add("client_secret")

    summary = get_serializer_for(_forwarded(), redaction).summary

    assert summary == f"GET /token?client_secret={REDACTED}&page=2 HTTP/1.1"


def test_forwarded_request_headers_are_redacted_and_body_is_empty():
    serializer = get_serializer_for(_forwarded(), Redaction())

    assert serializer.headers == f"Authorization: {REDACTED}\nhost: up.test"
    assert serializer.body == b""
    assert _forwarded().kind == "forwarded-request"


def test_request_is_serialized_with_the_headers_it_was_received_with():
    request = HttpRequest(method="GET", path="/", headers={"a": "1"})
    request.received_headers = request.headers.copy()
    request.headers["b"] = "2"

    assert get_serializer_for(request).headers == "a: 1"
