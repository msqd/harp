import math
import sys
from datetime import UTC, datetime

from sqlalchemy.exc import NoResultFound

from harp.controllers import GetHandler, RouteHandler, RouterPrefix, RoutingController
from harp.http import HttpRequest
from harp.models.transactions import Transaction
from harp.settings import PAGE_SIZE
from harp_apps.storage.models.flags import FLAGS_BY_NAME
from harp_apps.storage.types import InvalidCursor, IStorage

from ..filters import (
    AbstractMinMaxFacet,
    TransactionEndpointFacet,
    TransactionFlagFacet,
    TransactionMethodFacet,
    TransactionRemoteFacet,
    TransactionStatusFacet,
    TransactionTagFacet,
    TransactionTpdexFacet,
)
from ..filters.sidebar import choices_filter, min_max_filter, tag_filter
from .errors import api_error
from .models.transactions import TransactionFilters, TransactionFlagUpdate, TransactionList
from .models.transactions import Transaction as TransactionResponse


#: Beyond, the offset of the page does not fit the 64-bit integer the database takes.
MAX_PAGE = sys.maxsize // PAGE_SIZE


def _datetime_from_query(request: HttpRequest, name: str):
    """Parse an optional ISO 8601 query parameter as UTC, raising ``ValueError`` naming it when malformed or out of range."""
    value = request.query.get(name)
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed
    except (ValueError, OverflowError):
        raise ValueError(f"Invalid {name!r} datetime: expected ISO 8601, got {value!r}") from None


@RouterPrefix("/api/transactions")
class TransactionsController(RoutingController):
    def __init__(self, *, storage: IStorage):
        self.storage = storage
        self.facets = {
            facet.name: facet
            for facet in (
                TransactionEndpointFacet(),
                TransactionMethodFacet(),
                TransactionStatusFacet(),
                TransactionFlagFacet(),
                TransactionTpdexFacet(),
            )
        }

        self.tag_facet = TransactionTagFacet()
        self.remote_facet = TransactionRemoteFacet()

        super().__init__(handle_errors=False)

    @GetHandler("/filters")
    async def filters(self, request: HttpRequest):
        """Facet values with their counts over the search and period of the list, computed for each request."""
        try:
            filters, from_, to = self._parse_scope(request)
        except ValueError as exc:  # includes TooManyFacetValues
            return api_error(400, str(exc))

        counts = await self.storage.get_facet_counts(
            username=request.extensions.get("user") or "anonymous",
            text_search=request.query.get("search", ""),
            from_=from_,
            to=to,
        )
        sidebar = {name: self._sidebar_filter(facet, filters[name], counts) for name, facet in self.facets.items()}
        sidebar["tags"] = tag_filter(filters[self.tag_facet.name], counts=counts["tags"])
        return TransactionFilters.model_validate(sidebar)

    def _parse_scope(self, request: HttpRequest):
        """The facets (tags included) and the period of the request, parsed once: ``(filters, from_, to)``."""
        filters = {name: facet.parse(request.query) for name, facet in self.facets.items()}
        filters[self.tag_facet.name] = self.tag_facet.parse(request.query)
        return filters, _datetime_from_query(request, "from"), _datetime_from_query(request, "to")

    def _sidebar_filter(self, facet, current, counts):
        if isinstance(facet, AbstractMinMaxFacet):
            return min_max_filter(current)
        return choices_filter(facet, current, counts=counts[facet.name])

    @GetHandler("/")
    async def list(self, request: HttpRequest):
        try:
            page = max(int(request.query.get("page", 1)), 1)
        except ValueError:
            return api_error(400, "Invalid 'page': expected an integer")

        if page > MAX_PAGE:
            return api_error(400, "Invalid 'page': out of range")

        cursor = str(request.query.get("cursor", ""))

        try:
            filters, from_, to = self._parse_scope(request)
            filters[self.remote_facet.name] = self.remote_facet.parse(request.query)
        except ValueError as exc:
            return api_error(400, str(exc))

        try:
            results = await self.storage.get_transaction_list(
                with_messages=True,
                filters=filters,
                page=page,
                cursor=cursor,
                username=request.extensions.get("user") or "anonymous",
                text_search=request.query.get("search", ""),
                from_=from_,
                to=to,
            )
        except InvalidCursor as exc:
            return api_error(400, str(exc))

        return TransactionList(
            items=list(map(Transaction.to_dict, results.items)),
            pages=math.ceil(results.meta.get("total", 0) / PAGE_SIZE),
            total=results.meta.get("total", 0),
            inProgress=results.meta.get("in_progress", 0),
            perPage=PAGE_SIZE,
        )

    @GetHandler("/{id}")
    async def get(self, request: HttpRequest, id):
        transaction = await self.storage.get_transaction(
            id,
            username=request.extensions.get("user") or "anonymous",
        )

        if not transaction:
            return api_error(404, "Transaction not found")

        return TransactionResponse.model_validate(transaction.to_dict())

    @RouteHandler("/{id}/flags/{flag}", methods=["PUT", "DELETE"])
    async def set_user_flag(self, request: HttpRequest, id, flag):
        username = request.extensions.get("user", None) or "anonymous"
        flag_id = FLAGS_BY_NAME.get(flag)
        if flag_id is None:
            return api_error(400, "Unknown flag")

        try:
            await self.storage.set_user_flag(
                transaction_id=id,
                username=username,
                flag=flag_id,
                value=request.method != "DELETE",
            )
        except NoResultFound:
            return api_error(404, "Transaction not found")

        return TransactionFlagUpdate(success=True)
