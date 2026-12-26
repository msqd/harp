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
echo "$@" >> make-targets
[ -z "$MAKE_EXIT" ] || exit "$MAKE_EXIT"
mkdir -p harp_apps/dashboard/{frontend,next,web,web_next}
for build in $BUILT; do touch harp_apps/dashboard/$build/index.html; done
"""

UV_STUB = f"""#!/bin/bash
if [ "$1" = "build" ]; then
    mkdir -p dist
    cp README.md dist-readme
    "{sys.executable}" -c 'import os, zipfile
with zipfile.ZipFile("dist/harp-0.whl", "w") as z:
    for build in ("web", "web_next"):
        siblings = ["asset0" + suffix for suffix in os.environ["SIBLINGS_" + build].split()]
        names = siblings + ["asset%d" % i for i in range(int(os.environ["ASSETS_" + build]) - len(siblings))]
        for name in names + os.environ["EXTRA_" + build].split():
            z.writestr("/".join(("harp_apps/dashboard", build, name)), "")'
else
    shift 3  # run --no-project python
    exec "{sys.executable}" "$@"
fi
"""

UVX_STUB = """#!/bin/bash
exit "$TWINE_EXIT"
"""


BUILDS = ("web", "web_next")

#: The fewest files of a build the script lets through.
FEWEST = 10

both_builds = pytest.mark.parametrize("build", BUILDS)


def _run_build_wheel(tmp_path: Path, *, assets={}, siblings={}, extra={}, built=BUILDS, make_exit="", twine_exit=0):
    """Runs the script. ``assets``, ``siblings`` and ``extra`` say, per build, how many files the wheel holds, the
    suffixes of the compressed ones, and other files; a build left out is as it should be."""
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, content in (("make", MAKE_STUB), ("uv", UV_STUB), ("uvx", UVX_STUB)):
        (stubs / name).write_text(content)
        (stubs / name).chmod(0o755)

    work, original = tmp_path / "work", tmp_path / "original"
    (original / "dist").mkdir(parents=True)
    work.mkdir()
    (work / "README.md").write_text(README)

    contents = {}
    for build in BUILDS:
        contents[f"ASSETS_{build}"] = str(assets.get(build, FEWEST))
        contents[f"SIBLINGS_{build}"] = siblings.get(build, ".br .gz")
        contents[f"EXTRA_{build}"] = extra.get(build, "")

    result = subprocess.run(
        ["bash", str(BUILD_WHEEL)],
        cwd=work,
        capture_output=True,
        env={
            **os.environ,
            **contents,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "PWD_ORIG": str(original),
            "UV": "uv",
            "UVX": "uvx",
            "BUILT": " ".join(built),
            "MAKE_EXIT": str(make_exit),
            "TWINE_EXIT": str(twine_exit),
        },
    )
    return result, sorted(p.name for p in (original / "dist").iterdir())


def test_wheel_passing_both_checks_lands_in_dist(tmp_path):
    result, dist = _run_build_wheel(tmp_path)

    assert result.returncode == 0
    assert dist == ["harp-0.whl"]


def test_both_frontends_are_built(tmp_path):
    _run_build_wheel(tmp_path)

    assert "build-frontend" in (tmp_path / "work" / "make-targets").read_text().split()


def test_a_failing_frontend_build_leaves_dist_untouched(tmp_path):
    result, dist = _run_build_wheel(tmp_path, make_exit=2)

    assert result.returncode != 0
    assert dist == []


@both_builds
def test_a_frontend_build_without_a_page_leaves_dist_untouched(tmp_path, build):
    result, dist = _run_build_wheel(tmp_path, built={*BUILDS} - {build})

    assert result.returncode != 0
    assert f"harp_apps/dashboard/{build}/index.html is missing" in result.stderr.decode()
    assert dist == []


@both_builds
def test_wheel_failing_asset_guard_leaves_dist_untouched(tmp_path, build):
    result, dist = _run_build_wheel(tmp_path, assets={build: FEWEST - 1})

    assert result.returncode != 0
    assert dist == []


@both_builds
@pytest.mark.parametrize("siblings", ["", ".br", ".gz"])
def test_wheel_without_compressed_assets_leaves_dist_untouched(tmp_path, build, siblings):
    result, dist = _run_build_wheel(tmp_path, siblings={build: siblings})

    assert result.returncode != 0
    assert dist == []


@both_builds
def test_wheel_with_typescript_declarations_leaves_dist_untouched(tmp_path, build):
    result, dist = _run_build_wheel(tmp_path, extra={build: "index.d.ts"})

    assert result.returncode != 0
    assert dist == []


def test_wheel_failing_twine_check_leaves_dist_untouched(tmp_path):
    result, dist = _run_build_wheel(tmp_path, twine_exit=1)

    assert result.returncode != 0
    assert dist == []


def test_readme_is_packaged_as_it_is_in_the_repository(tmp_path):
    result, _ = _run_build_wheel(tmp_path)

    assert result.returncode == 0
    assert (tmp_path / "work" / "dist-readme").read_text() == README
