"""``harp server`` as the captures need it: clock frozen, loopback only, release version."""

import importlib.metadata
import sys

from freezegun import freeze_time
from packaging.version import Version

import harp
from docs._captures.seed import NOW

if __name__ == "__main__":
    # The git describe string of a dev checkout would end up in the header of every capture.
    harp.__version__ = harp.__revision__ = Version(importlib.metadata.version("harp-proxy")).base_version
    # Imported once the version is set: modules read it at import time.
    from harp.commandline import entrypoint
    from harp.config.builders.system import SystemBuilder

    # Proxy endpoints have no host setting: keep them off the network of whoever runs this.
    SystemBuilder.__init__.__kwdefaults__["hostname"] = "127.0.0.1"

    # real_asyncio keeps the event loop on the real monotonic clock, only wall-clock reads are frozen.
    with freeze_time(NOW, real_asyncio=True):
        sys.exit(entrypoint())
