from prometheus_client import Enum

#: Lifecycle of the server process, exposed as ``harp_state``: ``setup`` until the sockets are bound, ``up`` while
#: serving, ``teardown`` once a shutdown starts, ``down`` at exit.
STATE = Enum(
    "harp_state",
    "HARP status information.",
    states=["setup", "up", "teardown", "down"],
)
