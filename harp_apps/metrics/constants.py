from prometheus_client import Counter, Gauge, Histogram

CONTROLLER_REQUESTS = Counter(
    "harp_controller_requests",
    "Count of controller requests by route name, port and method.",
    ["name", "port", "method"],
)
CONTROLLER_REQUESTS_TIME = Histogram(
    "harp_controller_requests_time",
    "Histogram of controller requests processing time by route name, port and method (in seconds)",
    ["name", "port", "method"],
)
CONTROLLER_REQUESTS_IN_PROGRESS = Gauge(
    "harp_controller_requests_in_progress",
    "Gauge of controller requests by route name, port and method currently being processed",
    ["name", "port", "method"],
)
CONTROLLER_RESPONSES = Counter(
    "harp_controller_responses",
    "Count of controller responses by route name, port, method and status and status codes.",
    ["name", "port", "method", "status"],
)
CONTROLLER_EXCEPTIONS = Counter(
    "harp_controller_exceptions",
    "Count of exceptions raised in controllers by route name, port, method and exception type",
    ["name", "port", "method", "exception"],
)
REMOTE_REQUESTS = Counter(
    "harp_remote_requests",
    "Count of remote requests by route name and method.",
    ["name", "method"],
)
REMOTE_REQUESTS_TIME = Histogram(
    "harp_remote_requests_time",
    "Histogram of remote requests processing time by route name and method (in seconds)",
    ["name", "method"],
)
REMOTE_REQUESTS_IN_PROGRESS = Gauge(
    "harp_remote_requests_in_progress",
    "Gauge of remote requests by route name and method currently being processed",
    ["name", "method"],
)
REMOTE_RESPONSES = Counter(
    "harp_remote_responses",
    "Count of remote responses by route name, method and status and status codes.",
    ["name", "method", "status"],
)
REMOTE_EXCEPTIONS = Counter(
    "harp_remote_exceptions",
    "Count of exceptions raised in remotes by route name, method and exception type",
    ["name", "method", "exception"],
)
PROXY_ENDPOINT_UP = Gauge(
    "harp_proxy_endpoint_up",
    "1 when the url of an endpoint's remote is UP, 0 when it is DOWN or CHECKING.",
    ["endpoint", "url"],
)
PROXY_POOL_SIZE = Gauge(
    "harp_proxy_pool_size",
    "Number of urls of an endpoint's pool (default or fallback) currently available, that is not DOWN.",
    ["endpoint", "pool"],
)
PROXY_ENDPOINT_STATE_CHANGES = Counter(
    "harp_proxy_endpoint_state_changes",
    "Count of state transitions (UP, DOWN, CHECKING) of an endpoint's url.",
    ["endpoint", "url", "from", "to"],
)
HTTP_CACHE_LOOKUPS = Counter(
    "harp_http_cache_lookups",
    "Count of http cache lookups by result: hit, miss, or stale (a stale entry the upstream confirmed with a 304; one refreshed with a 200 counts as miss).",
    ["result"],
)
HTTP_CACHE_STORE_ERRORS = Counter(
    "harp_http_cache_store_errors",
    "Count of cache writes (new or refreshed entries) that failed, the response being served anyway.",
)
