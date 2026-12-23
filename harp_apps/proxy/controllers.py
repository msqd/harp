import re
import string
import unicodedata
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from functools import cached_property, lru_cache, partial
from ipaddress import IPv4Network, IPv6Network
from time import time
from httpx import URL, AsyncBaseTransport, AsyncClient, LocalProtocolError, codes
from multidict import CIMultiDict
from pyheck import shouty_snake
from typing import Optional, Sequence, cast, override
from urllib.parse import quote_from_bytes, unquote_to_bytes, urlencode, urlsplit
from whistle import IAsyncEventDispatcher

from harp import get_logger
from harp.http import (
    BaseHttpMessage,
    ClientDisconnected,
    ForwardedHttpRequest,
    HttpError,
    HttpRequest,
    HttpResponse,
    RejectedRequest,
)
from harp.http.decompression import is_decodable
from harp.http.utils import HOP_BY_HOP_HEADERS, hop_by_hop_names, parse_cache_control
from harp.models import Transaction
from harp.utils.api import api
from harp.utils.bytes import header_str
from harp.utils.guids import generate_transaction_id_ksuid
from harp.utils.tpdex import tpdex
from harp.settings import (
    DEFAULT_CLIENT_READ_TIMEOUT,
    DEFAULT_MIN_REQUEST_BODY_RATE,
    DEFAULT_REQUEST_BODY_GRACE_PERIOD,
)
from harp_apps.http_client.transports import AsyncFilterableTransport
from harp_apps.storage.constants import (
    CLIENT_DISCONNECTED,
    DEFAULT_MAX_RECORDED_BODY_SIZE,
    OVER_BUDGET_REQUEST_BODY,
    TRUNCATED_RESPONSE_BODY,
    UPSTREAM_DISCONNECTED,
)
from .adapters import HttpClientProxyAdapter, client_address, metric_url, strip_credentials
from .constants import (
    BREAK_ON_NETWORK_ERROR,
    BREAK_ON_UNHANDLED_EXCEPTION,
    ERR_BAD_REQUEST_MESSAGE,
    ERR_BAD_REQUEST_STATUS_CODE,
    ERR_BAD_REQUEST_VERBOSE_MESSAGE,
    ERR_UNAVAILABLE_STATUS_CODE,
    ERR_UNHANDLED_MESSAGE,
    ERR_UNHANDLED_STATUS_CODE,
    ERR_UNHANDLED_VERBOSE_MESSAGE,
    NETWORK_ERRORS,
)
from .events import (
    EVENT_FILTER_PROXY_REQUEST,
    EVENT_FILTER_PROXY_RESPONSE,
    EVENT_PROXY_ERROR,
    EVENT_TRANSACTION_ENDED,
    EVENT_TRANSACTION_MESSAGE,
    EVENT_TRANSACTION_REMOTE,
    EVENT_TRANSACTION_STARTED,
    HttpMessageEvent,
    ProxyErrorEvent,
    ProxyFilterEvent,
    TransactionEvent,
)
from .budget import REQUEST_BODY_COPIES, RequestBodyBudget
from .helpers import extract_tags_from_request
from .settings import TagsSettings
from .settings.remote import Remote
from .streams import (
    BudgetStream,
    MaxSizeStream,
    MinRateStream,
    RecordingStream,
    RequestBodyOverBudget,
    RequestBodyTooLarge,
    UpstreamResponseStream,
)

logger = get_logger(__name__)

# XXX: move to some type module ?
ProxyFilterResult = Optional[ProxyFilterEvent | HttpResponse | dict]


MAX_FORWARDED_URL_LENGTH = 65_536
"""Longest URL httpx accepts; anything longer is refused before it gets there."""
#: Request extension set once the request is handed to the transport: before that, no failure is the upstream's.
FORWARDED_EXTENSION = "harp_forwarded"

#: What of a received query string is forwarded as is: every printable ASCII character but the ones httpx would encode
#: anyway (``"``, ``<``, ``>``) or read as the end of the query (``#``). Spaces, controls and non-ASCII bytes are
#: percent-encoded, so nothing a client sends can leave the request line.
_QUERY_SAFE = "".join(c for c in string.punctuation if c not in '"#<>')


#: Response extension telling whether the upstream's response is a stream (see :func:`_is_streamed`).
STREAMED_EXTENSION = "harp_streamed"


def _query_of(request: HttpRequest) -> str:
    """The query string to forward: as received, unless a rule wrote to it (or there never was one to receive)."""
    if (raw_query := request.raw_query) is not None:
        return quote_from_bytes(raw_query, safe=_QUERY_SAFE)
    return urlencode(request.query) if request.query else ""


class ProxyRoutingError(Exception):
    """Raised when an incoming request path would route the proxy off its configured upstream origin."""


class AbstractHttpProxyController(ABC):
    name: Optional[str] = None
    """Controller name, also refered as endpoint name (for example in
    :class:`Transaction <harp.models.Transaction>`)."""

    remote: Remote
    """Base URL to proxy requests to."""

    _dispatcher: Optional[IAsyncEventDispatcher] = None
    """Event dispatcher for this controller."""

    @cached_property
    def dispatcher(self):
        """Read-only reference to the event dispatcher."""
        return self._dispatcher

    def __init__(
        self,
        remote: Remote,
        *,
        http_client: AsyncClient,
        dispatcher: Optional[IAsyncEventDispatcher] = None,
        name=None,
        logging=True,
        max_recorded_body_size: int = DEFAULT_MAX_RECORDED_BODY_SIZE,
        max_request_body_size: int | None = None,
        min_request_body_rate: int = DEFAULT_MIN_REQUEST_BODY_RATE,
        request_body_grace_period: float = DEFAULT_REQUEST_BODY_GRACE_PERIOD,
        client_read_timeout: float = DEFAULT_CLIENT_READ_TIMEOUT,
        request_body_budget: RequestBodyBudget | None = None,
        tags: TagsSettings | None = None,
        trusted_proxies: Sequence[IPv4Network | IPv6Network] = (),
    ):
        self.remote = remote
        if not isinstance(remote, Remote):
            raise TypeError(f"Expected Remote, got {type(remote).__name__}.")
        self.name = name or self.name
        self._logging = logging
        self._dispatcher = dispatcher or self._dispatcher
        self.max_recorded_body_size = max_recorded_body_size
        self.max_request_body_size = max_request_body_size
        self.min_request_body_rate = min_request_body_rate
        self.request_body_grace_period = request_body_grace_period
        self.client_read_timeout = client_read_timeout
        self.request_body_budget = request_body_budget
        self.tags = tags or TagsSettings()

        self.proxy = HttpClientProxyAdapter(
            http_client,
            trusted_proxies=trusted_proxies,
            extensions={"endpoint": self.name, "max_recorded_body_size": self.max_recorded_body_size},
        )

        self.initialize()

    @api("0.8")
    @abstractmethod
    async def __call__(self, request: HttpRequest) -> HttpResponse:
        """Handle an incoming request, produce a response."""
        raise NotImplementedError()

    def __repr__(self):
        return f"{type(self).__name__}({self.remote!r}, name={self.name!r})"

    def initialize(self):
        pass

    async def adispatch(self, event_id, event=None):
        """
        Shortcut method to dispatch an event using the controller's dispatcher, if there is one.

        :return: :class:`IEvent <whistle.IEvent>` or None
        """
        if self._dispatcher:
            return await self._dispatcher.adispatch(event_id, event)

    def debug(self, message, *args, **kwargs):
        self._log("debug", message, *args, **kwargs)

    def info(self, message, *args, **kwargs):
        self._log("info", message, *args, **kwargs)

    def warning(self, message, *args, **kwargs):
        self._log("warning", message, *args, **kwargs)

    def _log(self, level, message, *args, **kwargs):
        if not self._logging:
            return
        transaction: Transaction | None = kwargs.pop("transaction", None)
        if transaction:
            kwargs["transaction"] = transaction.id
            kwargs.update(transaction.extras)
        getattr(logger, level)(message, *args, **kwargs)


class HttpProxyController(AbstractHttpProxyController):
    """
    Adds the transaction logic and actual implementation to the abstract controller.
    """

    @api("0.8")
    async def filter_request(self, context: ProxyFilterEvent) -> ProxyFilterResult:
        return cast(
            ProxyFilterEvent,
            await self.adispatch(EVENT_FILTER_PROXY_REQUEST, context),
        )

    @api("0.8")
    async def filter_response(self, context: ProxyFilterEvent) -> ProxyFilterResult:
        return cast(
            ProxyFilterEvent,
            await self.adispatch(EVENT_FILTER_PROXY_RESPONSE, context),
        )

    @override
    async def __call__(self, request: HttpRequest) -> HttpResponse:
        response = await self._handle(request)
        # Whoever answers (upstream, cache, a rule, an error), the client gets the id to find the transaction by. The
        # client's own `x-request-id` never stands in for it, and an upstream's is replaced.
        if transaction := request.extensions.get("transaction"):
            response.headers["x-request-id"] = transaction.id
        return response

    async def _handle(self, request: HttpRequest) -> HttpResponse:
        limit, budget = self.max_request_body_size, self.request_body_budget
        if limit is not None and _declared_length(request) > limit:
            # Nothing read, nothing recorded: the body is refused on its declared size alone.
            return _rejection(RequestBodyTooLarge())
        if budget is not None and _declared_length(request) * REQUEST_BODY_COPIES > budget.limit:
            # It could never fit, even alone: too large rather than a wait that would never end.
            return _rejection(RequestBodyTooLarge())
        client = client_address(request.client_ipaddr, request.headers, self.proxy.trusted_proxies)
        if budget is not None and not budget.fits(_declared_length(request) * REQUEST_BODY_COPIES, client=client):
            # Not now, and nothing reserved: what the client declares is never charged, only what it sends.
            return _rejection(RequestBodyOverBudget())
        if limit is not None:
            request.stream = MaxSizeStream(request.stream, limit=limit)
        if budget is None:
            return await self._handle_body(request)
        # Charged before anything reads the body, so every reader is counted; released on every way out.
        request.stream = charged = BudgetStream(request.stream, budget=budget, client=client)
        try:
            return await self._handle_body(request)
        finally:
            charged.release()

    async def _handle_body(self, request: HttpRequest) -> HttpResponse:
        base_url = None
        # Applied before anything reads the body: the transaction recording does, as soon as it starts.
        request.stream = MinRateStream(
            request.stream,
            min_rate=self.min_request_body_rate,
            grace_period=self.request_body_grace_period,
            idle_timeout=self.client_read_timeout,
        )
        # Looked for in the headers as received: some are consumed, dropped or rewritten from here on.
        invalid_header = _find_header_with_control_character(request.headers)
        tags, dropped_tags = extract_tags_from_request(request, self.tags)
        context = await self.start_transaction(request, tags=tags)
        for name, reason in dropped_tags:
            self.debug("client tag dropped (%s): %s", reason, name, transaction=context.transaction)

        # If nothing prepared a ready to send response, it's time to forward the request.
        if not context.response:
            if invalid_header is not None:
                # ascii(): the name is the client's too, and ends up in the logs.
                message = f"Bad Request (header {ascii(invalid_header)} holds a control character)"
                return await self._reject(context.transaction, base_url, RejectedRequest(message))

            # do we have an available remote url? if not, we can stop there.
            try:
                base_url, full_url = await self._get_next_url_for(context)
                context.transaction.extras["remote"] = _remote_label(base_url)
                await self.adispatch(EVENT_TRANSACTION_REMOTE, TransactionEvent(context.transaction))
            except IndexError as exc:
                response = HttpError(
                    "Unavailable",
                    exception=exc,
                    verbose_message="Service Unavailable (no remote endpoint available)",
                    status=ERR_UNAVAILABLE_STATUS_CODE,
                )
                return await self.failure(context.transaction, base_url, response)
            except ProxyRoutingError as exc:
                response = HttpError(
                    ERR_BAD_REQUEST_MESSAGE,
                    exception=exc,
                    verbose_message=ERR_BAD_REQUEST_VERBOSE_MESSAGE,
                    status=ERR_BAD_REQUEST_STATUS_CODE,
                )
                return await self.failure(context.transaction, base_url, response)
            except RejectedRequest as exc:
                return await self._reject(context.transaction, base_url, exc)

            # todo: streaming should pass through to avoid reading all the content in memory (#1130)
            try:
                await context.request.aread()
            except RejectedRequest as exc:
                return await self._reject(context.transaction, base_url, exc)
            except ClientDisconnected as exc:
                # The body is incomplete: forwarding it would hand the upstream a request the client never made.
                context.transaction.markers.add(CLIENT_DISCONNECTED)
                response = HttpError("Client disconnected", exception=exc, status=ERR_BAD_REQUEST_STATUS_CODE)
                return await self.failure(context.transaction, base_url, response)

            # Attempt to forward the request to the remote server.
            try:
                self.debug(
                    f"▶▶ {context.request.method} {strip_credentials(full_url)}",
                    transaction=context.transaction,
                    extensions=request.extensions,
                )
                response = await self.forward(context.transaction, context, base_url, full_url)
            except Exception as exc:
                return await self.failure(context.transaction, self._answerable_for(request, base_url), exc)
            context.set_response(response)

        response = context.response
        context = await self.filter_response(context) or context
        if context.response is not response:
            # A filter answered in place of the upstream, whose body nobody will read.
            await response.stream.aclose()

        return self.stream_and_record(context.transaction, self._answerable_for(request, base_url), context.response)

    def stream_and_record(self, transaction: Transaction, base_url: Optional[str], response: HttpResponse):
        """Hand the response body to the client as it arrives, and end the transaction once it is over.

        At most :attr:`max_recorded_body_size` bytes of the body are recorded and held in memory. A longer body is
        still sent whole, and the transaction gets the ``truncated-response-body`` marker. A client going away before
        the end of the body leaves the transaction recorded with what was read, and the ``client-disconnected`` marker.
        An upstream breaking the body midway leaves it recorded the same way, with the ``upstream-disconnected`` marker.
        """

        # What the response said before the controller adds its own `x-request-id`: it is not recorded, it would make
        # every transaction's headers a blob of its own.
        headers = CIMultiDict(response.headers)

        async def on_end(stream: RecordingStream, error: Optional[Exception]) -> bool:
            disconnected = error is not None and _get_base_network_error_type(type(error)) is not None
            if error is not None and not disconnected:
                # Not the upstream going away (a decoding error, a bug): recorded as a failure, and it propagates.
                await self.failure(transaction, base_url, error)
                return False
            if error is not None:
                # The client already got the status and the headers: record that, not an error it never saw.
                await self.report_error(transaction, base_url, error)
                transaction.markers.add(UPSTREAM_DISCONNECTED)
                detail = f"{type(error).__name__}: {error}" if str(error) else type(error).__name__
                self.warning(f"upstream disconnected mid-body ({detail})", transaction=transaction)
            if stream.truncated:
                transaction.markers.add(TRUNCATED_RESPONSE_BODY)
            if error is None and stream.abandoned:
                transaction.markers.add(CLIENT_DISCONNECTED)
            recorded = HttpResponse(
                stream.recorded, status=response.status, headers=headers, extensions=response.extensions
            )
            recorded.created_at = response.created_at
            await self.end_transaction(transaction, recorded, first_byte_at=stream.first_byte_at)
            return disconnected

        response.stream = RecordingStream(response.stream, limit=self.max_recorded_body_size, on_end=on_end)
        return response

    async def forward(
        self,
        transaction: Transaction,
        context: ProxyFilterEvent,
        base_url: str,
        full_url: str,
    ) -> HttpResponse:
        """
        Forward the request to the remote server.

        :param transaction: The current transaction object.
        :param context: The proxy filter event context.
        :param base_url: The base URL of the remote server.
        :param full_url: The full URL to which the request is forwarded.
        :return: The HTTP response received from the remote server, its body streamed from the remote as it is read.
        """

        # Not the request itself: it holds the body, which must not live as long as the response does.
        extensions = context.request.extensions

        async def record_forwarded(remote_request) -> None:
            forwarded = ForwardedHttpRequest(
                method=remote_request.method,
                path=remote_request.url.raw_path.partition(b"?")[0].decode("ascii"),
                query=remote_request.url.params.multi_items(),
                headers=[(header_str(k), header_str(v)) for k, v in remote_request.headers.raw],
            )
            await self.adispatch(EVENT_TRANSACTION_MESSAGE, HttpMessageEvent(transaction, forwarded))
            extensions[FORWARDED_EXTENSION] = True

        response = await self.proxy.send(
            context.request, full_url, transaction=transaction, on_forward=record_forwarded
        )

        # Our cache answers this in the response extensions, and the adapter copies that answer into
        # `X-Cache` for the client's benefit. Reading the header back here instead would take the
        # answer from a public channel: an upstream behind a CDN sets `X-Cache` for its own cache
        # (CloudFront, Fastly and Varnish all do), and its hit would be recorded as ours.
        is_response_from_cache = bool(response.extensions.get("hishel_from_cache"))

        # Update the liveness of the remote URL. A response served from the cache never reached it: it says nothing.
        # A break_on status is a failure as soon as it is known; any other response is a success once its body
        # has been read whole (a body failing midway is reported as a failure instead, when the stream ends).
        on_complete = None
        if not is_response_from_cache:
            if self.remote.is_break_status(response.status_code):
                self.remote.notify_url_status(base_url, response.status_code)
            else:
                on_complete = partial(self.remote.notify_url_status, base_url, response.status_code)

        self.debug(
            f"◀◀ {response.status_code} {response.reason_phrase}{' (cached)' if is_response_from_cache else ''}",
            transaction=transaction,
        )

        # Filter out certain headers from the response. RFC 9110 §7.6.1 binds an intermediary in
        # both directions, so the upstream's connection-specific fields stop here just as the
        # client's do on the way out. The identifying `server`/`date` are dropped for their own
        # reasons, unrelated to the hop.
        dropped = hop_by_hop_names(response.headers) | {"server", "date"}
        headers = {k: v for k, v in response.headers.multi_items() if k.lower() not in dropped}
        # A body HARP decodes goes out decoded, without its `content-encoding`; any other goes out as it came.
        if is_decodable(response.headers.get("content-encoding")):
            headers.pop("content-encoding", None)
        elif "content-encoding" in headers:
            headers["content-encoding"] = response.headers["content-encoding"]  # every line of it

        # Store the status class in the transaction extras for later use
        transaction.extras["status_class"] = f"{response.status_code // 100}xx"

        # Store cache status and age if response was cached
        if is_response_from_cache:
            transaction.extras["cached"] = True
            # Age is how long ago we stored it, measured by our own clock. The `Age` header cannot
            # stand in for that either: the origin sets it to describe its own cache, not ours.
            created_at = response.extensions.get("hishel_created_at")
            if created_at is not None:
                transaction.extras["cache_age"] = int(time() - created_at)

        # The upstream's framing headers stop at this hop, so what they say about the body is kept for the grading.
        proxied = HttpResponse(
            b"",
            status=response.status_code,
            headers=headers,
            extensions={STREAMED_EXTENSION: _is_streamed(response.headers)},
        )
        proxied.stream = UpstreamResponseStream(response, on_complete=on_complete)
        return proxied

    @cached_property
    def _tells_when_forwarding(self) -> bool:
        """Whether the http client says when a request leaves for the transport (``on_forward``), as HARP's does."""
        transport = getattr(self.proxy.http_client, "_transport", None)
        while isinstance(transport, AsyncBaseTransport):
            if isinstance(transport, AsyncFilterableTransport):
                return True
            transport = getattr(transport, "next_transport", None)
        return False

    def _answerable_for(self, request: HttpRequest, base_url: Optional[str]) -> Optional[str]:
        """The remote a failure counts against: none for a request which never reached the transport.

        A client which does not tell (custom ``proxy_transport``) leaves every failure to the remote."""
        if self._tells_when_forwarding and not request.extensions.get(FORWARDED_EXTENSION):
            return None
        return base_url

    async def _get_next_url_for(self, context) -> tuple[str, str]:
        base_url = self.remote.get_url()
        if _has_control_or_space(context.request.path):
            raise ProxyRoutingError(context.request.path)
        # Only the path component of the incoming request may influence the upstream URL: urlsplit
        # drops a leading scheme/host ("http://evil/", "//evil/"). The forwarded URL is the endpoint's
        # origin and base path followed by that raw path, byte for byte. It is never re-parsed as a
        # reference against the base (urljoin would read "/http://evil/" or "/user:42" as a scheme),
        # so the origin is fixed by construction.
        try:
            raw_path = urlsplit(context.request.path).path
        except ValueError as exc:  # "//[x/": an authority urlsplit cannot parse
            raise ProxyRoutingError(context.request.path) from exc
        # With no dot segment, nothing between here and the upstream (httpx, an upstream decoding once)
        # has anything left to resolve, so the path forwarded stays below the base path as sent.
        if _has_dot_segment(raw_path):
            raise ProxyRoutingError(context.request.path)
        base = urlsplit(base_url)
        forwarded_url = f"{base.scheme}://{base.netloc}{_base_path_of(base_url)}{raw_path.lstrip('/')}"
        query = _query_of(context.request)
        full_url = forwarded_url + (f"?{query}" if query else "")
        if _is_overlong(full_url):
            raise RejectedRequest("Request path is too long.", status=414)
        return base_url, full_url

    async def failure(
        self,
        transaction: Transaction,
        base_url: Optional[str],
        response: Optional[Exception | BaseHttpMessage] = None,
    ):
        """
        Handle a failure scenario by updating the transaction status and creating an appropriate HttpError response.

        :param transaction: The current transaction object.
        :param base_url: The base URL of the remote server.
        :param response: The response or exception that caused the failure.
        :return: The final HttpResponse object.
        """
        transaction.extras["status_class"] = "ERR"

        if isinstance(response, Exception):
            response = await self.report_error(transaction, base_url, response)

        return await self.end_transaction(transaction, response)

    async def _reject(self, transaction: Transaction, base_url: Optional[str], exc: RejectedRequest) -> HttpResponse:
        """End the transaction of a request refused while it was read, answering with the refusal's status and headers."""
        if isinstance(exc, RequestBodyOverBudget):
            transaction.markers.add(OVER_BUDGET_REQUEST_BODY)
        return await self.failure(transaction, base_url, HttpError(exc.message, exception=exc, status=exc.status))

    async def report_error(self, transaction: Transaction, base_url: Optional[str], exc: Exception) -> HttpError:
        """
        Turn an exception into an :class:`HttpError`, count it against the remote's liveness when ``break_on`` says so,
        and dispatch the proxy error event.

        :param transaction: The current transaction object.
        :param base_url: The base URL of the remote server.
        :param exc: The exception that caused the failure.
        :return: The error describing it.
        """
        error_kind = BREAK_ON_UNHANDLED_EXCEPTION
        error_name = shouty_snake(type(exc).__name__)

        if network_error_type := _get_base_network_error_type(type(exc)):
            error_kind = BREAK_ON_NETWORK_ERROR
            _status_code, _message, _verbose_message = NETWORK_ERRORS[network_error_type]
            error = HttpError(_message, exception=exc, status=_status_code, verbose_message=_verbose_message)
        else:
            error = HttpError(
                ERR_UNHANDLED_MESSAGE,
                exception=exc,
                status=ERR_UNHANDLED_STATUS_CODE,
                verbose_message=ERR_UNHANDLED_VERBOSE_MESSAGE,
            )

        # A LocalProtocolError is our side refusing to send the request: it says nothing about the upstream.
        if error_kind in self.remote.settings.break_on and not isinstance(exc, LocalProtocolError):
            if base_url and self.remote[base_url].failure(error_name):
                self.remote.refresh()

        await self.adispatch(EVENT_PROXY_ERROR, ProxyErrorEvent(transaction, error))
        return error

    async def end_transaction(
        self,
        transaction: Transaction,
        response: BaseHttpMessage | Exception,
        *,
        first_byte_at: Optional[float] = None,
    ) -> HttpResponse:
        """
        Finalize the transaction and dispatch relevant events.

        :param transaction: The current transaction object.
        :param response: The response or exception that concluded the transaction.
        :param first_byte_at: When the first byte of the response body went out to the client, if any did. Without
            it, the first byte is the last one.
        :return: The final HttpResponse object.
        """
        transaction.finished_at = datetime.now(UTC)
        transaction.elapsed = round(
            (datetime.now(UTC).timestamp() - transaction.started_at.timestamp()) * 1000,
            2,
        )
        transaction.ttfb = (
            transaction.elapsed
            if first_byte_at is None
            else min(transaction.elapsed, round((first_byte_at - transaction.started_at.timestamp()) * 1000, 2))
        )

        if isinstance(response, HttpError):
            transaction.extras["status_class"] = "ERR"
            self.warning(
                f"◀ {type(response).__name__} {response.message} ({transaction.elapsed}ms)",
                transaction=transaction,
            )
        elif isinstance(response, HttpResponse):
            reason = codes.get_reason_phrase(response.status)
            self.info(
                f"◀ {response.status} {reason} ({transaction.elapsed}ms)",
                transaction=transaction,
            )
        else:
            raise ValueError(f"Invalid final message type: {type(response)}")

        if transaction.extras.get("status_class") == "ERR":
            transaction.tpdex = 0
        else:
            transaction.tpdex = tpdex(
                transaction.ttfb if response.extensions.get(STREAMED_EXTENSION) else transaction.elapsed
            )

        # Dispatch message event for response
        await self.adispatch(EVENT_TRANSACTION_MESSAGE, HttpMessageEvent(transaction, response))
        # Dispatch transaction ended event
        await self.adispatch(EVENT_TRANSACTION_ENDED, TransactionEvent(transaction))

        if isinstance(response, HttpError):
            return HttpResponse(
                response.verbose_message,
                status=response.status,
                headers=response.exception.headers if isinstance(response.exception, RejectedRequest) else None,
                content_type="text/plain",
                extensions={"reason_phrase": response.verbose_message},
            )

        return cast(HttpResponse, response)

    async def start_transaction(self, request: HttpRequest, *, tags=None) -> ProxyFilterEvent:
        """
        Create a new transaction from the incoming request, generating a new (random, but orderable according to the
        instant it happens) transaction ID.

        Once created, it runs the request filters, then dispatches the EVENT_TRANSACTION_STARTED event to allow storage
        applications (or anything else) to react to this creation, then it dispatches the EVENT_TRANSACTION_MESSAGE
        event to allow to react to the fact this transaction contained a request.

        :return: Transaction
        """
        # RFC 9110 §7.6.1: `Connection` applies to the message as received. Apply it now, before rules run, so a
        # header a rule injects later is not mistaken for one the client marked as hop-by-hop.
        for name in _connection_named_headers(request.headers):
            request.headers.popall(name, None)
        request.headers.popall("connection", None)

        request.received_headers = CIMultiDict(request.headers)

        # create the context, an event that will be passed through the transaction lifecycle.
        context = ProxyFilterEvent(
            self.name,
            request=request,
            transaction=Transaction(
                id=generate_transaction_id_ksuid(),
                type="http",
                started_at=datetime.now(UTC),
                endpoint=self.name,
                tags=tags,
            ),
        )

        request.extensions["transaction"] = context.transaction

        # If the request cache control asked for cache to be disabled, mark it in transaction.
        request_cache_control = request.headers.get("cache-control")
        if request_cache_control:
            request_cache_control = parse_cache_control(request_cache_control)
            if request_cache_control.no_cache:
                context.transaction.extras["no_cache"] = True

        # XXX for now, we use transaction "extras" to store searchable data for later
        context.transaction.extras["method"] = request.method

        self.info(f"▶ {request.method} {request.path}", transaction=context.transaction)

        # allow filtering the incoming messsage/transaction before the transaction is stored
        context.update(await self.filter_request(context))

        # dispatch transaction started event, after the filters so markers they set (skip-storage) are seen
        # we don't really want to await this, should run in background ? or use an async queue ?
        await self.adispatch(EVENT_TRANSACTION_STARTED, TransactionEvent(context.transaction))

        # dispatch message event for request
        try:
            await self.adispatch(
                EVENT_TRANSACTION_MESSAGE,
                HttpMessageEvent(context.transaction, request, max_body_size=self.max_recorded_body_size),
            )
        except RejectedRequest as exc:
            # recording the request reads its body, which the client did not send fast enough, or over the budget
            context.set_response(await self._reject(context.transaction, None, exc))

        return context


#: Media types of responses meant to be read as they come: graded on their time to first byte.
STREAMING_MEDIA_TYPES = frozenset({"text/event-stream", "application/x-ndjson", "application/stream+json"})


def _is_streamed(headers) -> bool:
    """Whether the upstream's response is a stream, graded on its time to first byte: its media type (parameters and
    case ignored) is a streaming one. A body of no declared length is not enough."""
    media_type = headers.get("content-type", "").partition(";")[0].strip().lower()
    return media_type in STREAMING_MEDIA_TYPES


def _rejection(rejected: RejectedRequest) -> HttpResponse:
    """The answer to a request refused before anything was read or recorded."""
    return HttpResponse(rejected.message, status=rejected.status, headers=rejected.headers, content_type="text/plain")


def _declared_length(request: HttpRequest) -> int:
    """The request's declared ``Content-Length``, or 0 when it has none or none that makes sense."""
    try:
        return max(int(request.headers.get("content-length", 0)), 0)
    except ValueError:
        return 0


def _connection_named_headers(headers) -> set:
    """Header names the message's own `Connection` field marks as connection-specific."""
    return hop_by_hop_names(headers) - HOP_BY_HOP_HEADERS


def _is_overlong(url: str) -> bool:
    """Whether the url is too long for httpx, as received or once percent-encoded."""
    if len(url) > MAX_FORWARDED_URL_LENGTH:
        return True
    # Encoding makes at most 12 bytes of one character: shorter urls are not worth parsing.
    return len(url) * 12 > MAX_FORWARDED_URL_LENGTH and len(str(URL(url))) > MAX_FORWARDED_URL_LENGTH


@lru_cache
def _remote_label(base_url: str) -> str:
    """The remote as recorded on a transaction: computed once per remote url, not once per request."""
    return metric_url(base_url)


@lru_cache
def _base_path_of(base_url: str) -> str:
    """The upstream subtree an endpoint exposes, as a path prefix ending in a slash.

    This is the part of the endpoint url that a relative reference resolves against, so a request with
    no dot segment always lands inside it. An endpoint url with no path of its own exposes the whole
    origin, which gives "/".
    """
    return urlsplit(base_url).path.rsplit("/", 1)[0] + "/"


def _has_control_or_space(raw_path: str) -> bool:
    """Whether a raw request path holds a byte no valid request target carries (<= 0x20 or 0x7f).

    URL parsers strip or drop such bytes (leading C0 and space, tabs and newlines anywhere), so a path
    holding one does not read the same before and after parsing. HTTP/1.1 refuses them, h2 lets them
    through in ":path".
    """
    return any(char <= " " or char == "\x7f" for char in raw_path)


#: Control characters no header value may hold: all of C0 but the tab, and DEL (RFC 9110 §5.5).
_HEADER_CONTROL_CHARACTER = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")


def _find_header_with_control_character(headers) -> Optional[str]:
    """The name of the first header whose value holds a control character, if any."""
    return next((name for name, value in headers.items() if _HEADER_CONTROL_CHARACTER.search(value)), None)


_PATH_SEPARATOR = re.compile(r"[/\\]")
_DOT_SEGMENT = re.compile(r"\.{1,2}")
# Overlong UTF-8 forms of "." "/" and "\\" that lenient decoders accept (a strict one rejects them).
_OVERLONG_UTF8 = {
    b"\xc0\xae": b".",
    b"\xe0\x80\xae": b".",
    b"\xf0\x80\x80\xae": b".",
    b"\xc0\xaf": b"/",
    b"\xe0\x80\xaf": b"/",
    b"\xc1\x9c": b"\\",
    b"\xe0\x81\x9c": b"\\",
}
_MAX_DECODING_ROUNDS = 8


def _decoded_as_any_upstream_might(raw_path: str) -> str:
    """The path after every decoding a lenient upstream may apply: repeated percent-decoding, overlong
    UTF-8 and Unicode (NFKC) normalisation, until nothing changes."""
    data = raw_path.encode()
    for _ in range(_MAX_DECODING_ROUNDS):
        previous = data
        data = unquote_to_bytes(data)
        for overlong, char in _OVERLONG_UTF8.items():
            data = data.replace(overlong, char)
        data = unicodedata.normalize("NFKC", data.decode(errors="replace")).encode()
        if data == previous:
            break
    return data.decode()


def _has_dot_segment(raw_path: str) -> bool:
    """Whether a raw path holds a "." or ".." segment, as any normaliser on the way could read one.

    Separators are "/", "\\" and their encodings, dots may be literal or encoded, in any case and any
    mix. Beyond a plain decoding, a segment counts as a dot segment when an upstream may reduce it to
    one: ";" parameters are dropped ("..;"), a NUL truncates, and the path is decoded again, accepts
    overlong UTF-8 and applies Unicode normalisation (fullwidth dots). A dot inside a segment
    (".well-known", "v1.2", "a%2eb") is not a dot segment.
    """
    decoded = _decoded_as_any_upstream_might(raw_path)
    for segment in _PATH_SEPARATOR.split(decoded):
        segment = segment.split("\x00", 1)[0].split(";", 1)[0]
        if _DOT_SEGMENT.fullmatch(segment):
            return True
    return False


@lru_cache
def _get_base_network_error_type(exc_type):
    for _type in NETWORK_ERRORS:
        if issubclass(exc_type, _type):
            return _type
