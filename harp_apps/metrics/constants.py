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
