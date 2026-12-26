"""
The generator of the documentation images (``make docs-assets``). Neither graphviz nor chromium is needed here: the
tools it calls are stood in for by small scripts put first on the ``PATH``.
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from docs._captures import __main__ as generator
from docs._captures.__main__ import DIAGRAMS, ROOT, capture, main, render_diagrams, require_free, write_config
from docs._captures.seed import DETAILS_TRANSACTION_ID, NOW, build_transactions, seed
from docs._captures.serve import ignore_system_configuration
from harp.config import ConfigurationBuilder
from harp.config.builders import configuration
from harp.utils.network import get_available_network_port
from harp_apps.storage.models import Base


def describe(transactions):
    return [(t.id, t.endpoint, t.started_at, t.elapsed, t.extras, request) for t, request in transactions]


def fake_tool(monkeypatch, directory: Path, name: str, code: str):
    directory.mkdir(exist_ok=True)
    path = directory / name
    path.write_text(f"#!{sys.executable}\n{code}")
    path.chmod(0o755)
    monkeypatch.setenv("PATH", str(directory), prepend=":")


def test_seed_data_is_the_same_on_every_call():
    assert describe(build_transactions()) == describe(build_transactions())


def test_seed_data_lies_in_the_past_of_the_frozen_clock():
    assert all(transaction.finished_at <= NOW for transaction, _ in build_transactions())


def test_seed_data_has_unique_ids():
    ids = [transaction.id for transaction, _ in build_transactions()]

    assert len(ids) == len(set(ids))


def test_the_detailed_transaction_is_the_most_recent_one():
    transactions = [transaction for transaction, _ in build_transactions()]

    assert max(transactions, key=lambda t: t.started_at).id == DETAILS_TRANSACTION_ID


def test_seed_writes_the_messages_and_the_bodies_of_the_detailed_transaction(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'harp.db'}"

    async def run():
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await seed(url)
        async with engine.connect() as conn:
            transactions = (await conn.execute(text("select count(*) from transactions"))).scalar()
            messages = (await conn.execute(text("select count(*) from messages"))).scalar()
            query = text("select kind, summary, body from messages where transaction_id = :id order by kind")
            details = (await conn.execute(query, {"id": DETAILS_TRANSACTION_ID})).all()
        await engine.dispose()
        return transactions, messages, details

    transactions, messages, details = asyncio.run(run())

    assert messages == 2 * transactions == 2 * len(list(build_transactions()))
    assert [(kind, summary) for kind, summary, _ in details] == [
        ("request", "POST /v2/charges HTTP/1.1"),
        ("response", "HTTP/1.1 201 Created"),
    ]
    assert all(body for _, _, body in details)


def test_config_only_listens_on_loopback_and_only_names_example_hosts(tmp_path):
    ports = {"dashboard": 1234, "payments": 1235, "geocoding": 1236, "weather": 1237}

    config = yaml.safe_load(write_config(tmp_path, ports).read_text())

    assert config["dashboard"]["host"] == "127.0.0.1"
    assert config["dashboard"]["port"] == 1234
    endpoints = config["proxy"]["endpoints"]
    assert {e["name"]: e["port"] for e in endpoints} == {"payments": 1235, "geocoding": 1236, "weather": 1237}
    assert all(e["remote"]["endpoints"][0]["url"] == f"https://{e['name']}.example.com" for e in endpoints)


def test_a_busy_port_is_refused_before_anything_starts():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]

        with pytest.raises(RuntimeError, match=str(port)):
            require_free([port])


def test_capture_starts_nothing_on_a_busy_port(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: pytest.fail("started something"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        ports = {name: listener.getsockname()[1] for name in ("dashboard", "payments", "geocoding", "weather")}

        with pytest.raises(RuntimeError, match="is in use"):
            capture(tmp_path, ports)


def test_each_diagram_source_is_rendered_to_an_svg_next_to_it(tmp_path, monkeypatch):
    fake_tool(
        monkeypatch,
        tmp_path / "bin",
        "dot",
        "import sys\nfrom pathlib import Path\n"
        "_, fmt, source, _, target = sys.argv\n"
        "Path(target).write_text(fmt + ' ' + Path(source).read_text())\n",
    )
    (tmp_path / "one.dot").write_text("digraph one {}")
    (tmp_path / "two.dot").write_text("digraph two {}")

    render_diagrams(tmp_path)

    assert (tmp_path / "one.svg").read_text() == "-Tsvg digraph one {}"
    assert (tmp_path / "two.svg").read_text() == "-Tsvg digraph two {}"


def test_a_failing_graphviz_fails_the_command(tmp_path, monkeypatch):
    fake_tool(monkeypatch, tmp_path / "bin", "dot", "raise SystemExit(1)")
    (tmp_path / "one.dot").write_text("digraph one {")

    with pytest.raises(subprocess.CalledProcessError):
        render_diagrams(tmp_path)


@pytest.mark.parametrize(
    "arguments, expected",
    [([], ["diagrams", "captures"]), (["diagrams"], ["diagrams"]), (["captures"], ["captures"])],
)
def test_the_command_generates_what_it_is_asked_for(monkeypatch, arguments, expected):
    generated = []
    monkeypatch.setattr("docs._captures.__main__.render_diagrams", lambda: generated.append("diagrams"))
    monkeypatch.setattr("docs._captures.__main__.capture", lambda output: generated.append("captures"))

    main(arguments)

    assert generated == expected


def test_every_diagram_source_has_its_svg_and_is_rendered_by_the_docs():
    sources = sorted(DIAGRAMS.glob("*.dot"))
    page = (ROOT / "docs/contribute/images.rst").read_text()

    assert sources
    for source in sources:
        assert source.with_suffix(".svg").exists()
        assert f".. graphviz:: ../images/diagrams/{source.name}" in page


@pytest.mark.subprocess
def test_capture_serves_the_seeded_harp_to_the_browser_script_then_stops_it(tmp_path, monkeypatch):
    seen = tmp_path / "seen.json"
    ports = {name: get_available_network_port() for name in ("dashboard", "payments", "geocoding", "weather")}
    fake_tool(
        monkeypatch,
        tmp_path / "bin",
        "node",
        f"""
import json, socket, sys
from urllib.request import urlopen

_, script, base_url, output, now, details_id = sys.argv
system = json.load(urlopen(base_url + "/api/system"))
with socket.socket(socket.AF_INET6) as other_interface:
    beyond_loopback = other_interface.connect_ex(("::1", {ports["payments"]})) == 0
seen = {{
    "base_url": base_url,
    "now": now,
    "endpoint": json.load(urlopen(base_url + "/api/transactions/" + details_id))["endpoint"],
    "sampled_at": json.load(urlopen(base_url + "/api/system/storage"))["sampled_at"]["transactions"],
    "version": system["version"],
    "revision": system["revision"],
    "beyond_loopback": beyond_loopback,
}}
open({str(seen)!r}, "w").write(json.dumps(seen))
""",
    )

    capture(tmp_path / "output", ports)

    result = json.loads(seen.read_text())
    assert result["base_url"] == f"http://127.0.0.1:{ports['dashboard']}"
    assert result["now"] == result["sampled_at"] == NOW.isoformat()
    assert result["endpoint"] == "payments"
    assert not result["beyond_loopback"]
    # The release the checkout is heading to, never the git describe string of the day.
    assert not set(result["version"]) - set("0123456789.")
    assert result["revision"] == result["version"]
    require_free(ports.values())


#: Everything HARP takes from the environment as a setting, whatever the case of the configuration prefixes.
HARP_VARIABLES = (
    "HARP_STORAGE__URL",
    "harp_storage__url",
    "Harp_Dashboard__Port",
    "DEFAULT__HARP_STORAGE__URL",
    "default__harp_storage__blobs__type",
    "HARP_DEBUG",
    "HARP_EDITION",
    "DEBUG",
    "LOGGING",
    "LOGGING_FORMAT",
    "LOGGING_SQL",
)

#: What the tools need to run, and must keep.
TOOL_VARIABLES = ("PATH", "HOME", "PLAYWRIGHT_BROWSERS_PATH", "HTTP_PROXY", "https_proxy", "NO_PROXY", "SSL_CERT_FILE")


@pytest.fixture
def started(monkeypatch):
    """The processes the generator starts, as ``(command, environment)``, none of them actually run."""
    processes = []

    class Server:
        pid = None

        def __init__(self, command, *, env=None, **kwargs):
            processes.append((command, env))

        def wait(self, timeout=None):
            pass

    monkeypatch.setattr(
        generator.subprocess, "run", lambda command, *, env=None, **kw: processes.append((command, env))
    )
    monkeypatch.setattr(generator.subprocess, "Popen", Server)
    monkeypatch.setattr(generator, "wait_until_up", lambda url, server: None)
    monkeypatch.setattr(generator.os, "killpg", lambda pid, signum: None)

    async def no_seed(url):
        pass

    monkeypatch.setattr(generator, "seed", no_seed)
    return processes


def test_no_process_gets_a_harp_setting_from_the_environment(tmp_path, monkeypatch, started):
    for name in HARP_VARIABLES:
        monkeypatch.setenv(name, "hostile")
    for name in TOOL_VARIABLES[2:]:
        monkeypatch.setenv(name, "needed")
    (tmp_path / "one.dot").write_text("digraph one {}")
    ports = {name: get_available_network_port() for name in ("dashboard", "payments", "geocoding", "weather")}

    render_diagrams(tmp_path)
    capture(tmp_path / "output", ports)

    assert [Path(command[0]).name for command, _ in started] == [
        "dot",
        Path(sys.executable).name,
        Path(sys.executable).name,
        "node",
    ]
    for command, env in started:
        assert env is not None, command
        harp_settings = {k: v for k, v in env.items() if k in HARP_VARIABLES}
        assert not harp_settings, command
        assert {name: env[name] for name in TOOL_VARIABLES} == {name: os.environ[name] for name in TOOL_VARIABLES}
    # The update check of the captured instance is switched off by the generator itself.
    assert started[2][1]["HARP_NO_UPDATE_CHECK"] == "1"


def test_every_harp_process_ignores_the_system_configuration_files(tmp_path, started):
    ports = {name: get_available_network_port() for name in ("dashboard", "payments", "geocoding", "weather")}

    capture(tmp_path / "output", ports)

    harp_processes = [command for command, _ in started if command[0] == sys.executable]
    assert [command[1:4] for command in harp_processes] == [
        ["-m", "docs._captures.serve", "db:migrate"],
        ["-m", "docs._captures.serve", "server"],
    ]


def test_the_system_configuration_files_are_not_read(tmp_path, monkeypatch):
    system = tmp_path / "harp.yml"
    system.write_text("storage:\n  url: sqlite+aiosqlite:///hostile.db\n")
    monkeypatch.setattr(configuration, "DEFAULT_SYSTEM_CONFIG_FILENAMES", (str(system),))
    assert ConfigurationBuilder().build()["storage"].url.path.endswith("hostile.db")

    ignore_system_configuration()

    assert not ConfigurationBuilder().build()["storage"].url.path.endswith("hostile.db")


@pytest.mark.subprocess
def test_capture_leaves_alone_the_database_of_the_environment(tmp_path, monkeypatch):
    database = tmp_path / "mine.db"
    url = f"sqlite+aiosqlite:///{database}"
    for name in ("HARP_STORAGE__URL", "harp_storage__url", "DEFAULT__HARP_STORAGE__URL"):
        monkeypatch.setenv(name, url)
    # Neither is read from the directory the command is run from, nor from the home.
    (tmp_path / ".env").write_text(f"HARP_STORAGE__URL={url}\n")
    (tmp_path / "harp.yml").write_text(f"storage:\n  url: {url}\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    # A proxy of the maintainer must not stand between the generator and its own instance.
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    ports = {name: get_available_network_port() for name in ("dashboard", "payments", "geocoding", "weather")}
    fake_tool(monkeypatch, tmp_path / "bin", "node", "")

    capture(tmp_path / "output", ports)

    assert not database.exists()


@pytest.mark.subprocess
def test_harp_started_for_the_captures_does_not_migrate_the_database_of_the_machine(tmp_path):
    database = tmp_path / "machine.db"
    system = tmp_path / "system.yml"
    system.write_text(f"storage:\n  url: sqlite+aiosqlite:///{database}\n")
    own = tmp_path / "own.yml"
    own.write_text("{}")
    # Stands for /etc/harp.yml, which a test cannot write, then runs the module as the generator does.
    stand_in = (
        "import runpy, sys\n"
        "from harp.config.builders import configuration\n"
        f"configuration.DEFAULT_SYSTEM_CONFIG_FILENAMES = ({str(system)!r},)\n"
        f"sys.argv = ['serve', 'db:migrate', 'up', 'head', '-f', {str(own)!r}]\n"
        "runpy.run_module('docs._captures.serve', run_name='__main__')\n"
    )

    subprocess.run(
        [sys.executable, "-c", stand_in], check=True, cwd=tmp_path, env=generator.environment(PYTHONPATH=str(ROOT))
    )

    assert not database.exists()
