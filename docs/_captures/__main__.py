"""
Regenerate the images of the docs: ``python -m docs._captures [diagrams|captures]``, both when omitted.

``diagrams`` renders each ``docs/images/diagrams/*.dot`` to an SVG next to it, for readers that cannot run Sphinx (the
docs render the ``.dot`` sources themselves). ``captures`` fills a throwaway SQLite database with the data of
:mod:`docs._captures.seed`, serves the real dashboard on it and takes the screenshots of ``docs/user/images``.
"""

import argparse
import asyncio
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from docs._captures.seed import DETAILS_TRANSACTION_ID, ENDPOINTS, NOW, seed

ROOT = Path(__file__).resolve().parents[2]
DIAGRAMS = ROOT / "docs/images/diagrams"
CAPTURES = ROOT / "docs/user/images"

#: Fixed, not picked at random: the settings page shows them, and a capture must not change between two runs.
PORTS = {"dashboard": 49701, **{name: port for port, name in enumerate(ENDPOINTS, 49711)}}

CONFIG = """\
storage:
  url: sqlite+aiosqlite:///harp.db
dashboard:
  host: 127.0.0.1
  port: {port}
  auth:
    type: none
proxy:
  endpoints:
{endpoints}"""

ENDPOINT = """\
    - name: {name}
      port: {port}
      remote:
        endpoints:
          - url: https://{name}.example.com
"""


#: What HARP reads as settings from the environment (``harp.config``, ``harp.__init__``, ``harp._logging``).
HARP_SETTING = re.compile(r"(default__)?harp_|logging(_|$)|debug$", re.IGNORECASE)


def environment(**variables) -> dict:
    """
    The environment of the processes this command starts: the caller's (tools, browser path, proxies), but for the HARP
    settings, which would win over the configuration of the captures, down to the database the migrations run on.
    """
    return {**{k: v for k, v in os.environ.items() if not HARP_SETTING.match(k)}, **variables}


def write_config(directory: Path, ports: dict) -> Path:
    endpoints = "".join(ENDPOINT.format(name=name, port=ports[name]) for name in ENDPOINTS)
    path = directory / "harp.yml"
    path.write_text(CONFIG.format(port=ports["dashboard"], endpoints=endpoints))
    return path


def require_free(ports):
    """Refuse to go on when a port is taken: the browser would capture whatever already answers on it."""
    for port in ports:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as exc:
                raise RuntimeError(f"Port {port} is in use, free it and run again.") from exc


def wait_until_up(url: str, server: subprocess.Popen, timeout: float = 60):
    deadline = time.monotonic() + timeout
    # No proxy: the instance is on loopback, whatever the caller's environment says.
    direct = build_opener(ProxyHandler({}))
    while time.monotonic() < deadline and server.poll() is None:
        try:
            direct.open(url, timeout=2).close()
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"HARP did not come up on {url}, see its output above.")


def render_diagrams(directory: Path = DIAGRAMS):
    for source in sorted(directory.glob("*.dot")):
        subprocess.run(
            ["dot", "-Tsvg", str(source), "-o", str(source.with_suffix(".svg"))], check=True, env=environment()
        )


def capture(output: Path = CAPTURES, ports: dict = PORTS):
    require_free(ports.values())
    # HARP_NO_UPDATE_CHECK: the captured instance asks nothing of the package index, its header would follow releases.
    env = environment(PYTHONPATH=str(ROOT), HARP_NO_UPDATE_CHECK="1")

    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        config = write_config(directory, ports)
        # The database is relative to the working directory, so that no capture shows where the temporary one is.
        subprocess.run(
            [sys.executable, "-m", "docs._captures.serve", "db:migrate", "up", "head", "-f", str(config)],
            check=True,
            env=env,
            cwd=directory,
        )
        asyncio.run(seed(f"sqlite+aiosqlite:///{directory / 'harp.db'}"))

        server = subprocess.Popen(
            [sys.executable, "-m", "docs._captures.serve", "server", "-f", str(config)],
            env=env,
            cwd=directory,
            start_new_session=True,
        )
        try:
            base_url = f"http://127.0.0.1:{ports['dashboard']}"
            wait_until_up(f"{base_url}/api/system", server)
            output.mkdir(parents=True, exist_ok=True)
            script = Path(__file__).with_name("capture.mjs")
            subprocess.run(
                ["node", str(script), base_url, str(output), NOW.isoformat(), DETAILS_TRANSACTION_ID],
                check=True,
                env=env,
            )
        finally:
            os.killpg(server.pid, signal.SIGTERM)
            server.wait(timeout=30)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m docs._captures", description="Regenerate the images of the docs.")
    parser.add_argument("what", nargs="?", choices=["diagrams", "captures"], help="both when omitted")
    what = parser.parse_args(argv).what

    if what in (None, "diagrams"):
        render_diagrams()
    if what in (None, "captures"):
        capture(CAPTURES)


if __name__ == "__main__":
    main()
