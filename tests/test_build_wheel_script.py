"""``bin/build_wheel`` must not publish a wheel into ``dist/`` before it has passed its checks.

The script runs against stubbed ``make``, ``uv`` and ``uvx`` executables, so no network and no frontend build are
needed: the stubs only decide how many dashboard assets the wheel holds and whether ``twine check`` passes.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

BUILD_WHEEL = Path(__file__).resolve().parent.parent / "bin" / "build_wheel"

README = "# Harp\n\nPeople & Credits\n"

MAKE_STUB = """#!/bin/bash
mkdir -p harp_apps/dashboard/frontend harp_apps/dashboard/web
touch harp_apps/dashboard/web/index.html
"""

UV_STUB = f"""#!/bin/bash
if [ "$1" = "build" ]; then
    mkdir -p dist
    cp README.md dist-readme
    "{sys.executable}" -c 'import os, zipfile
with zipfile.ZipFile("dist/harp-0.whl", "w") as z:
    siblings = ["asset0" + suffix for suffix in os.environ["SIBLINGS"].split()]
    for name in siblings + ["asset%d" % i for i in range(int(os.environ["WEB_ASSETS"]) - len(siblings))]:
        z.writestr("harp_apps/dashboard/web/" + name, "")'
else
    shift 3  # run --no-project python
    exec "{sys.executable}" "$@"
fi
"""

UVX_STUB = """#!/bin/bash
exit "$TWINE_EXIT"
"""


def _run_build_wheel(tmp_path: Path, *, web_assets: int, twine_exit: int, siblings: str = ".br .gz"):
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, content in (("make", MAKE_STUB), ("uv", UV_STUB), ("uvx", UVX_STUB)):
        (stubs / name).write_text(content)
        (stubs / name).chmod(0o755)

    work, original = tmp_path / "work", tmp_path / "original"
    (original / "dist").mkdir(parents=True)
    work.mkdir()
    (work / "README.md").write_text(README)

    result = subprocess.run(
        ["bash", str(BUILD_WHEEL)],
        cwd=work,
        capture_output=True,
        env={
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "PWD_ORIG": str(original),
            "UV": "uv",
            "UVX": "uvx",
            "WEB_ASSETS": str(web_assets),
            "TWINE_EXIT": str(twine_exit),
            "SIBLINGS": siblings,
        },
    )
    return result, sorted(p.name for p in (original / "dist").iterdir())


def test_wheel_passing_both_checks_lands_in_dist(tmp_path):
    result, dist = _run_build_wheel(tmp_path, web_assets=10, twine_exit=0)

    assert result.returncode == 0
    assert dist == ["harp-0.whl"]


def test_wheel_failing_asset_guard_leaves_dist_untouched(tmp_path):
    result, dist = _run_build_wheel(tmp_path, web_assets=9, twine_exit=0)

    assert result.returncode != 0
    assert dist == []


@pytest.mark.parametrize("siblings", ["", ".br", ".gz"])
def test_wheel_without_compressed_assets_leaves_dist_untouched(tmp_path, siblings):
    result, dist = _run_build_wheel(tmp_path, web_assets=10, twine_exit=0, siblings=siblings)

    assert result.returncode != 0
    assert dist == []


def test_wheel_failing_twine_check_leaves_dist_untouched(tmp_path):
    result, dist = _run_build_wheel(tmp_path, web_assets=10, twine_exit=1)

    assert result.returncode != 0
    assert dist == []


def test_readme_is_packaged_as_it_is_in_the_repository(tmp_path):
    result, _ = _run_build_wheel(tmp_path, web_assets=10, twine_exit=0)

    assert result.returncode == 0
    assert (tmp_path / "work" / "dist-readme").read_text() == README
