import json

import pytest

from harp_apps.dashboard.controllers.errors import api_error


@pytest.mark.parametrize(
    "status, code",
    [
        (400, "invalid_parameter"),
        (401, "unauthorized"),
        (403, "forbidden"),
        (404, "not_found"),
        (405, "method_not_allowed"),
        (415, "unsupported_media_type"),
        (500, "internal_error"),
    ],
)
def test_envelope(status, code):
    response = api_error(status, "Why.")

    assert response.status == status
    assert response.content_type == "application/json"
    assert json.loads(response.body) == {"status": status, "code": code, "message": "Why."}


def test_envelope_keeps_the_given_headers():
    response = api_error(405, "Why.", headers={"Allow": "GET"})

    assert response.headers["allow"] == "GET"
