from typing import Any, Literal

from .base import Number, _Response, absent_when_none

# Dates are strings here: transactions are validated once ``Transaction.to_dict`` has written them (``...Z``).


class TransactionMessage(_Response):
    id: int
    transaction_id: str
    kind: str
    summary: str
    headers: str = absent_when_none()
    body: str = absent_when_none()
    created_at: str


class Transaction(_Response):
    ttfb: Number | None
    id: str
    type: str
    endpoint: str = absent_when_none()
    started_at: str
    finished_at: str = absent_when_none()
    elapsed: Number = absent_when_none()
    tpdex: int = absent_when_none()
    messages: list[TransactionMessage]
    tags: dict[str, str]
    #: Open object. Keys without a value are left out.
    extras: dict[str, Any]
    markers: list[str]


class TransactionList(_Response):
    items: list[Transaction]
    pages: int
    total: int
    inProgress: int
    perPage: int


class TransactionFlagUpdate(_Response):
    success: bool


class FacetValue(_Response):
    name: str
    count: int


class ChoicesFilter(_Response):
    values: list[FacetValue]
    current: list[str] | None
    #: What the ``NULL`` value is called. Only there on facets that offer it.
    fallbackName: str = absent_when_none()


class MinMax(_Response):
    min: Number | None
    max: Number | None


class MinMaxFilter(_Response):
    values: list[Literal["min", "max"]]
    current: MinMax


class TagsFilter(_Response):
    values: dict[str, list[FacetValue]]
    current: dict[str, list[str]] | None


class TransactionFilters(_Response):
    endpoint: ChoicesFilter
    method: ChoicesFilter
    status: ChoicesFilter
    flag: ChoicesFilter
    tpdex: MinMaxFilter
    tags: TagsFilter
