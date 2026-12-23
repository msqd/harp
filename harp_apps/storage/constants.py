from datetime import timedelta
from enum import Enum


class TimeBucket(Enum):
    YEAR = "year"
    MONTH = "month"
    WEEK = "week"
    DAY = "day"
    HOUR = "hour"
    MINUTE = "minute"


# Transaction markers that control storage behavior
SKIP_STORAGE = "skip-storage"
SKIP_REQUEST_STORAGE = "skip-request-storage"
SKIP_RESPONSE_STORAGE = "skip-response-storage"
SKIP_REQUEST_BODY_STORAGE = "skip-request-body-storage"
SKIP_RESPONSE_BODY_STORAGE = "skip-response-body-storage"
SKIP_REQUEST_HEADERS_STORAGE = "skip-request-headers-storage"
SKIP_RESPONSE_HEADERS_STORAGE = "skip-response-headers-storage"

# Transaction markers set by the storage worker when it sheds data under pressure
SHED_MESSAGES = "shed-messages"
SHED_BODIES = "shed-bodies"

# Transaction markers set by the storage worker when a `Cache-Control: no-store` suppressed a payload (ADR-0002, #927)
NO_STORE_REQUEST = "no-store-request"
NO_STORE_RESPONSE = "no-store-response"

# Transaction markers set when a recording cap cuts data (#911)
TRUNCATED_REQUEST_BODY = "truncated-request-body"
TRUNCATED_RESPONSE_BODY = "truncated-response-body"

# How much of a request or response body HARP records, and holds in memory per body, at most (#911)
DEFAULT_MAX_RECORDED_BODY_SIZE = 1024 * 1024

# Transaction marker set when the client went away before the end of the response body (#911)
CLIENT_DISCONNECTED = "client-disconnected"

# Transaction marker set when the request body was refused because request bodies held in memory filled the budget (#2006)
OVER_BUDGET_REQUEST_BODY = "over-budget-request-body"

# Transaction marker set when the upstream broke the connection after the response started (#1225)
UPSTREAM_DISCONNECTED = "upstream-disconnected"

# An unfinished transaction younger than this is in progress, an older one is abandoned (#397)
IN_PROGRESS_MAX_AGE = timedelta(minutes=5)

# Transaction marker added when listing to an unfinished transaction older than ``IN_PROGRESS_MAX_AGE``, never stored (#397)
ABANDONED = "abandoned"

# Widths of the tag name and tag value columns, which bound the tags a client can set (#1646)
TAG_NAME_MAX_LENGTH = 64
TAG_VALUE_MAX_LENGTH = 255

#: Name prefix of the metrics persisting what the storage worker dropped under pressure, suffixed by kind.
DROPPED_METRIC_PREFIX = "storage.dropped."
