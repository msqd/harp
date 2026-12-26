from datetime import datetime as DateTime
from decimal import Decimal
from typing import Literal

from .base import Number, _Response, absent_when_none


class OverviewBucket(_Response):
    """The traffic of one period. ``count``, ``errors`` and the means are ``null`` where nothing was stored."""

    datetime: DateTime
    count: int | None
    errors: int | None
    cached: int
    meanDuration: Number | None
    #: A string on PostgreSQL, which averages integers as decimals.
    meanTpdex: Number | Decimal | None
    #: The storage dropped items during this period: what it holds is only a part of the traffic.
    partial: bool
    #: How many items were dropped, per kind. Only there on partial buckets.
    dropped: dict[str, int] = absent_when_none()


class OverviewErrors(_Response):
    count: int
    rate: Number


class OverviewSampling(_Response):
    rate: Number


class Overview(_Response):
    transactions: list[OverviewBucket]
    errors: OverviewErrors
    count: int
    meanDuration: Number
    #: A string on PostgreSQL, unless no bucket has a score: then the number 100.
    meanTpdex: Number | Decimal
    timeRange: Literal["1h", "24h", "7d", "1m", "1y"]
    sampling: OverviewSampling


class SummaryPoint(_Response):
    datetime: DateTime
    value: int


class SummaryTpdex(_Response):
    mean: int
    data: list[SummaryPoint]


class SummaryRate(_Response):
    rate: Decimal
    period: Literal["sec", "min", "hour", "day"]
    data: list[SummaryPoint]


class OverviewSummary(_Response):
    tpdex: SummaryTpdex
    transactions: SummaryRate
    errors: SummaryRate
