from types import TracebackType
from typing import Optional, Self, Type

from httpx import AsyncBaseTransport, Request, Response
from whistle import IAsyncEventDispatcher

from harp import get_logger
from harp_apps.http_client.events import (
    EVENT_FILTER_HTTP_CLIENT_REQUEST,
    EVENT_FILTER_HTTP_CLIENT_RESPONSE,
    HttpClientFilterEvent,
)

logger = get_logger(__name__)

#: Request extension holding an async callable told about the request at the moment it leaves. The cache carries it
#: in the request metadata, under the same key.
ON_FORWARD_EXTENSION = "harp_on_forward"


class AsyncFilterableTransport(AsyncBaseTransport):
    def __init__(self, transport: AsyncBaseTransport, dispatcher: IAsyncEventDispatcher):
        self._transport = transport
        self._dispatcher = dispatcher

    async def handle_async_request(self, request: Request) -> Response:
        event = HttpClientFilterEvent(request)
        await self._dispatcher.adispatch(EVENT_FILTER_HTTP_CLIENT_REQUEST, event)
        # Never sent, whoever set it: a client's was answered by our server, and the body is ready to go with the head.
        event.request.headers.pop("expect", None)
        logger.debug("▶▶▶", request=str(event.request), headers=event.request.headers)
        upstream = None
        if not event.response:
            # The request leaves now: below the cache, after the filters. Whoever asked to know, learns what is sent.
            if on_forward := event.request.extensions.get(ON_FORWARD_EXTENSION):
                await on_forward(event.request)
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
