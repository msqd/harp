from types import TracebackType
from typing import Optional, Self, Type

from httpx import AsyncBaseTransport, Request, Response
from whistle import IAsyncEventDispatcher

from harp import get_logger
from harp.models.redaction import DEFAULT_REDACTED_HEADERS, REDACTED, HeaderNames
from harp_apps.http_client.events import (
    EVENT_FILTER_HTTP_CLIENT_REQUEST,
    EVENT_FILTER_HTTP_CLIENT_RESPONSE,
    HttpClientFilterEvent,
)
from harp_apps.http_client.extensions import DELIVERY_EXTENSION, HARP_EXTENSION, ON_FORWARD_EXTENSION, Delivery

logger = get_logger(__name__)


class _LoggableHeaders:
    """The request headers as the debug log shows them: the default credential headers and those the transaction
    redacts read ``REDACTED``, as in storage. A rule opting a header out of storage redaction does not opt it out here:
    logs travel further than the database.

    Worked out only when a log line is rendered, so with debug off a request only pays for creating this object:
    structlog's JSON renderer reads ``__structlog__`` (a JSON object), the console and key-value renderers ``repr``."""

    def __init__(self, request: Request):
        self._request = request

    def __structlog__(self) -> dict[str, str]:
        redacted = HeaderNames(DEFAULT_REDACTED_HEADERS)
        if (redaction := self._request.extensions.get(HARP_EXTENSION, {}).get("redaction")) is not None:
            redacted.update(redaction.headers)
        return {name: REDACTED if name in redacted else value for name, value in self._request.headers.items()}

    def __repr__(self) -> str:
        return repr(self.__structlog__())


class AsyncFilterableTransport(AsyncBaseTransport):
    def __init__(self, transport: AsyncBaseTransport, dispatcher: IAsyncEventDispatcher):
        self._transport = transport
        self._dispatcher = dispatcher

    async def handle_async_request(self, request: Request) -> Response:
        # Read from the request received: a filter may replace the request, or its extensions.
        on_forward = request.extensions.get(ON_FORWARD_EXTENSION)
        delivery = request.extensions.get(DELIVERY_EXTENSION, Delivery())
        delivery.held = True
        event = HttpClientFilterEvent(request)
        await self._dispatcher.adispatch(EVENT_FILTER_HTTP_CLIENT_REQUEST, event)
        # Never sent, whoever set it: a client's was answered by our server, and the body is ready to go with the head.
        event.request.headers.pop("expect", None)
        logger.debug("▶▶▶", request=str(event.request), headers=_LoggableHeaders(event.request))
        upstream = None
        if not event.response:
            # The request leaves now: below the cache, after the filters. Whoever asked to know, learns what is sent.
            if on_forward:
                await on_forward(event.request)
            delivery.held = False
            event.response = upstream = await self._transport.handle_async_request(event.request)
        await self._dispatcher.adispatch(EVENT_FILTER_HTTP_CLIENT_RESPONSE, event)
        if upstream is not None and event.response is not upstream:
            await upstream.aclose()
        logger.debug(
            "◀◀◀",
            response=str(event.response),
            cache_control=event.response.headers.get("cache-control"),
        )
        return event.response

    async def aclose(self) -> None:
        await self._transport.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]] = None,
        exc_value: Optional[BaseException] = None,
        traceback: Optional[TracebackType] = None,
    ) -> None:
        await self.aclose()
