"""
The Settings (:mod:`harp.settings`) module contains hardcoded configuration for Harp. This is probably only handy
for the young days of harp, and will be replaced by something less hard-coded later.

Contents
--------

"""

__title__ = "Settings"

import builtins
from os import environ

#: Pagination size for api endpoints
PAGE_SIZE = 40

#: Default timeout for http requests
DEFAULT_TIMEOUT = 30.0

#: Seconds a client may stay silent in the middle of a request before the server hangs up.
DEFAULT_CLIENT_READ_TIMEOUT = 30.0

#: Bytes per second a request body must average once the grace period is over.
DEFAULT_MIN_REQUEST_BODY_RATE = 1024

#: Seconds during which a request body is not held to the minimum rate.
DEFAULT_REQUEST_BODY_GRACE_PERIOD = 10.0

#: Seconds a client may take to accept a part of a response, on top of the time it, what the server buffers ahead of it
#: and 1 MiB of the kernel's send buffer take at the minimum rate.
DEFAULT_CLIENT_WRITE_TIMEOUT = 30.0

#: Bytes per second setting the deadline of each part of a response, not a floor on the rate a client reads at.
DEFAULT_MIN_RESPONSE_BODY_RATE = 1024

#: Concurrent HTTP/2 streams a client may keep open on one connection. Hypercorn's own default is 100.
DEFAULT_HTTP2_MAX_CONCURRENT_STREAMS = 32

#: Connections the operating system queues for the server to accept (the ``listen`` backlog), Hypercorn's default.
DEFAULT_SERVER_BACKLOG = 100

#: Force environment override (dev or prod)
HARP_ENV = environ.pop("HARP_ENV", None)
if HARP_ENV is not None:
    HARP_ENV = HARP_ENV.strip().lower()
    if HARP_ENV not in ("dev", "prod"):
        HARP_ENV = None


def is_test_context():
    return getattr(builtins, "__pytest__", False)
