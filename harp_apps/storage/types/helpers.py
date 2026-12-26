from datetime import datetime
from typing import TypedDict


class TransactionsGroupedByTimeBucket(TypedDict):
    datetime: datetime
    count: int
    errors: int
    cached: int
    meanDuration: float
    meanTpdex: float | None
    tpdexCount: int
    """How many of the ``count`` transactions have a TPDEX: the weight of ``meanTpdex``."""
