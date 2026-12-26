from typing import Literal

from .base import _Response

ErrorCode = Literal[
    "invalid_parameter",
    "unauthorized",
    "forbidden",
    "not_found",
    "method_not_allowed",
    "unsupported_media_type",
    "internal_error",
]


class ApiError(_Response):
    """The one error response of the dashboard API."""

    status: int
    code: ErrorCode
    message: str
