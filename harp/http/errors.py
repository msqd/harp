import traceback
from functools import cached_property
from typing import Optional

import harp
from multidict import MultiDict, MultiDictProxy

from .typing import BaseHttpMessage


class RejectedRequest(Exception):
    """Raised while reading a request that must be answered with an error status and not be processed further."""

    def __init__(self, message: str, /, *, status: int = 400, headers: Optional[dict] = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.headers = headers or {}


class ClientDisconnected(Exception):
    """Raised while reading a request body when the client went away before sending all of it."""


class UpstreamDisconnected(Exception):
    """Raised while streaming a response body when the upstream broke the connection after the response started.

    The transaction is already recorded by the time it is raised, and its cause is the underlying error. The response
    bridge aborts the client's response on it without reporting an error to the server."""


class HttpError(BaseHttpMessage):
    kind = "error"

    def __init__(
        self,
        message: str,
        /,
        *,
        exception: Optional[Exception] = None,
        status=500,
        verbose_message=None,
    ):
        super().__init__()
        self.message = message
        self.exception = exception
        self.status = status
        self.verbose_message = verbose_message or message

    @cached_property
    def headers(self) -> MultiDictProxy:
        return MultiDictProxy(MultiDict())

    @cached_property
    def body(self) -> bytes:
        if self.exception:
            msg = str(self.exception)
            out = type(self.exception).__name__
            if msg:
                out += f": {msg}"
            if harp.DEBUG:
                out += "\n\n" + "".join(traceback.format_exception(self.exception))
            return out.encode()
        return self.message.encode()
