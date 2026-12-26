from harp.http import JsonHttpResponse

from .models.errors import ApiError, ErrorCode

#: The stable code of each error status the dashboard API answers.
ERROR_CODES: dict[int, ErrorCode] = {
    400: "invalid_parameter",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    415: "unsupported_media_type",
    500: "internal_error",
}


def api_error(status: int, message: str, *, headers: dict = None) -> JsonHttpResponse:
    """The one error response of the dashboard API."""
    error = ApiError(status=status, code=ERROR_CODES[status], message=message)
    return JsonHttpResponse(error, status=status, headers=headers)
