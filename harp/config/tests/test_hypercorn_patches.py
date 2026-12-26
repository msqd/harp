"""The adapter replaces parts of hypercorn: a version without one of them is refused at startup, not left unprotected."""

import subprocess
import sys

SCRIPT = """
from hypercorn.asyncio.task_group import TaskGroup
from hypercorn.asyncio.tcp_server import TCPServer
from hypercorn.protocol.h2 import H2Protocol, StreamBuffer
from hypercorn.protocol.h11 import H11Protocol
from hypercorn.protocol.ws_stream import WSStream

from harp.config.adapters.hypercorn import patch_hypercorn

originals = {(owner, name): getattr(owner, name) for owner, name in [
    (H11Protocol, "_check_protocol"),
    (H11Protocol, "_create_stream"),
    (H11Protocol, "handle"),
    (H11Protocol, "stream_send"),
    (H2Protocol, "_handle_events"),
    (H2Protocol, "initiate"),
    (H2Protocol, "send_task"),
    (H2Protocol, "stream_send"),
    (StreamBuffer, "pop"),
    (TCPServer, "_close"),
    (TCPServer, "_initiate_server_close"),
    (TCPServer, "_read_data"),
    (TCPServer, "protocol_send"),
    (TCPServer, "run"),
    (TaskGroup, "spawn_app"),
    (WSStream, "_send_error_response"),
]}
patch_hypercorn()
for (owner, name), original in originals.items():
    assert getattr(owner, name) is not original, f"{name} is not patched"
patched = {key: getattr(*key) for key in originals}
patch_hypercorn()
assert patched == {key: getattr(*key) for key in originals}, "patched twice"

for missing in originals:
    for (owner, name), original in originals.items():
        setattr(owner, name, original)
    delattr(*missing)
    try:
        patch_hypercorn()
    except AttributeError as exc:
        assert missing[1] in str(exc)
    else:
        raise AssertionError(f"{missing} can disappear unnoticed")
"""


def test_a_hypercorn_without_a_patched_attribute_is_refused():
    # in its own process: the patches last as long as the process does
    result = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, timeout=60)

    assert result.returncode == 0, result.stderr
