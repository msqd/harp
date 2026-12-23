import traceback
from html import escape

from asgiref.typing import ASGIReceiveCallable, ASGISendCallable, Scope
from hypercorn.utils import LifespanFailureError
from whistle import AsyncEventDispatcher, Event, IAsyncEventDispatcher

from harp import get_logger
from harp.http import AlreadyHandledHttpResponse, HttpRequest, HttpResponse, RejectedRequest
from harp.settings import DEFAULT_CLIENT_WRITE_TIMEOUT, DEFAULT_MIN_RESPONSE_BODY_RATE

from ..utils.signatures import resolve_arguments
from ..utils.types import typeof
from .bridge.requests import HttpRequestAsgiBridge
from .bridge.responses import HttpResponseAsgiBridge, SendTimedOut, timed_send
from .events import (
    EVENT_CORE_CONTROLLER,
    EVENT_CORE_REQUEST,
    EVENT_CORE_RESPONSE,
    EVENT_CORE_STARTED,
    EVENT_CORE_VIEW,
    ControllerEvent,
    RequestEvent,
    ResponseEvent,
    ViewEvent,
)

logger = get_logger(__name__)


class ASGIKernel:
    dispatcher: IAsyncEventDispatcher

    def __init__(
        self,
        *,
        dispatcher=None,
        resolver=None,
        debug=False,
        handle_errors=True,
        send_timeout: float = DEFAULT_CLIENT_WRITE_TIMEOUT,
        min_send_rate: float = DEFAULT_MIN_RESPONSE_BODY_RATE,
    ):
        """``send_timeout`` and ``min_send_rate`` bound the time a client may take to accept a response, see
        :class:`~harp.asgi.bridge.responses.HttpResponseAsgiBridge`."""
        from harp.controllers import DefaultControllerResolver

        self.dispatcher = dispatcher or AsyncEventDispatcher()
        # TODO IControllerResolver ? What contract do we expect ?
        self.resolver = resolver or DefaultControllerResolver()
        self.started = False
        self.debug = debug
        self.handle_errors = handle_errors
        self.send_timeout = send_timeout
        self.min_send_rate = min_send_rate

    async def __call__(self, scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable):
        asgi_type = scope.get("type", None)

        if asgi_type == "http":
            # A controller may write its response itself (the dashboard's static files): it is held to the same
            # send timeout as the bridge.
            controller_send = timed_send(send, send_timeout=self.send_timeout, min_send_rate=self.min_send_rate)
            try:
                response = await self.handle_http(scope, receive, controller_send)
            except SendTimedOut:
                logger.warning("Client too slow to take the response, cut after the send timeout.", path=scope["path"])
                return
            if isinstance(response, AlreadyHandledHttpResponse):
                return
            bridge = HttpResponseAsgiBridge(
                response, send, receive, send_timeout=self.send_timeout, min_send_rate=self.min_send_rate
            )
            return await bridge.send()

        if asgi_type == "lifespan":
            await receive()
            # TODO: there are more than just the lifespan.startup event, maybe handle all messages possible or at
            # least ignore the ones we're not interested in.
            # See: https://asgi.readthedocs.io/en/latest/specs/lifespan.html
            try:
                await self.dispatcher.adispatch(EVENT_CORE_STARTED, Event())
            except Exception as exc:
                raise LifespanFailureError(EVENT_CORE_STARTED, repr(exc)) from exc

            self.started = True
            return

        if asgi_type == "websocket":
            # NOT IMPLEMENTED YET!
            # This is ignored here to avoid huge errors in the console. Whatever implements it must go through the
            # same controllers, so that the dashboard authentication also gates any upgrade.
            return

        raise RuntimeError(f'Unable to handle request, invalid type "{asgi_type}".')

    async def _resolve_http_controller(self, request: HttpRequest):
        """
        Resolves the controller for the given request, aka the callable that will handle the request. If we fail to do
        so, we will have hard time building a response for the user, and thus we raise an error.

        Resolving the controller involves two steps:
        - first, we use `self.resolver` to find a controller for the request.
          See `harp.controllers.ControllerResolver`

        :param request:
        :return:
        """
        controller = await self.resolver.resolve(request)
        if not controller:
            raise RuntimeError("Unable to find request controller using resolver.")

        event = ControllerEvent(request, controller)
        await self.dispatcher.adispatch(EVENT_CORE_CONTROLLER, event)

        if not event.controller:
            raise RuntimeError("Unable to find request controller after controller event dispatch.")

        return event.controller

    async def _execute_http_controller(self, controller, request: HttpRequest, send: ASGISendCallable):
        """Executes the given controller and make all efforts to build a http response."""
        args = resolve_arguments(controller, request=request, asgi_send=send)
        response = await controller(*args)

        # if the controller returned anything that is not a response, maybe some view listener can create one from this
        # value (for example for json data, etc.).
        if not isinstance(response, HttpResponse):
            event = ViewEvent(request, response)
            await self.dispatcher.adispatch(EVENT_CORE_VIEW, event)
            response = event.response or response

        # if after the view event has been dispatched we still don't have a response, we have to raise an error.
        if not isinstance(response, HttpResponse):
            raise RuntimeError(
                f"Response did not start despite the efforts made (controller return value is "
                f"{typeof(response)} after controller view event was dispatched)."
            )

        # the core response event may want to filter the response, for example to add some headers, etc.
        event = ResponseEvent(request, response)
        await self.dispatcher.adispatch(EVENT_CORE_RESPONSE, event)
        return event.response or response

    async def handle_http(self, scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable):
        try:
            request = HttpRequest(HttpRequestAsgiBridge(scope, receive))
        except RejectedRequest as exc:
            return HttpResponse(exc.message, status=exc.status, headers=exc.headers, content_type="text/plain")

        if not self.started:
            return HttpResponse(
                "Unhandled server error: Cannot access service provider, the lifespan.startup asgi event "
                "probably never went through.",
                status=500,
                content_type="text/plain",
            )

        response_started = False

        async def tracking_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            return await self.do_handle_http(request, tracking_send)

        except SendTimedOut:
            raise

        except Exception as exc:
            if not self.handle_errors:
                raise

            logger.exception("Unhandled exception while handling request")
            if response_started:
                # The response is already on the wire: a second "http.response.start" would be a protocol error.
                raise
            if self.debug:
                return HttpResponse(
                    f"<h1>Internal Server Error</h1><h2>{escape(type(exc).__name__)}: {escape(str(exc))}</h2> "
                    f"<pre>{escape(traceback.format_exc())}</pre>",
                    status=500,
                    content_type="text/html",
                )
            return HttpResponse("Internal Server Error", status=500, content_type="text/plain")

    async def do_handle_http(self, request: HttpRequest, send: ASGISendCallable):
        event = RequestEvent(request)
        await self.dispatcher.adispatch(EVENT_CORE_REQUEST, event)

        if event.controller:
            return await self._execute_http_controller(event.controller, request, send)

        controller = await self._resolve_http_controller(request)
        return await self._execute_http_controller(controller, request, send)
