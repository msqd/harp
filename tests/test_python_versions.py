"""The supported Python range, capped at the newest tested minor; classifiers, CI and the pinned default interpreter agree."""

import re
import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())
WORKFLOWS = ROOT / ".github" / "workflows"
WORKFLOW = (WORKFLOWS / "cicd.yml").read_text()
TESTED = {"3.13", "3.14", "3.15"}
PYTHON_JOBS = {
    "test-backend-core",
    "test-backend-apps",
    "test-backend-e2e",
    "test-backend-subprocess",
    "test-python-package",
}


def _split_jobs(text: str) -> dict[str, str]:
    """Workflow text split per top-level job."""
    chunks = re.split(r"^  (?=[a-z][\w-]*:\n)", text, flags=re.MULTILINE)
    return {chunk.split(":", 1)[0]: chunk for chunk in chunks[1:]}


def _jobs() -> dict[str, str]:
    return _split_jobs(WORKFLOW)


def test_requires_python_is_capped_at_the_newest_tested_minor():
    assert PYPROJECT["project"]["requires-python"] == ">=3.13,<3.16"


def test_classifiers_list_exactly_the_tested_versions():
    prefix = "Programming Language :: Python :: "
    classifiers = PYPROJECT["project"]["classifiers"]
    versions = {c.removeprefix(prefix) for c in classifiers if re.fullmatch(rf"{prefix}3\.\d+", c)}
    assert versions == TESTED


def test_every_python_job_runs_every_tested_version():
    jobs = _jobs()
    assert PYTHON_JOBS <= jobs.keys()
    for name in PYTHON_JOBS:
        assert set(re.findall(r'"(3\.\d+)"', jobs[name])) == TESTED, name
        assert "github.event_name == 'pull_request' && '[\"3.13\"]'" in jobs[name], name


def test_default_interpreter_is_pinned_within_requires_python():
    """A plain `uv sync` must not pick a newer interpreter than the supported range."""
    pinned = (ROOT / ".python-version").read_text().strip()
    assert re.fullmatch(r"3\.\d+", pinned)
    assert f"{pinned}.0" in SpecifierSet(PYPROJECT["project"]["requires-python"])
    assert ".python-version" not in (ROOT / ".gitignore").read_text().splitlines()


def test_every_uv_job_has_a_pinned_interpreter():
    """A job running uv with no matrix, no setup-python and no `--python` falls back on `.python-version`."""
    default_pinned = (ROOT / ".python-version").is_file()
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in _split_jobs(workflow.read_text()).items():
            if not re.search(r"\buv (sync|run)\b", job):
                continue
            explicit = re.search(r"python-version:|uses: actions/setup-python|--python[ =]|UV_PYTHON", job)
            assert explicit or default_pinned, f"{workflow.name}:{name} may pick any interpreter"


def test_every_matrix_job_pins_uv_to_the_matrix_interpreter():
    """`.python-version` overrides the setup-python interpreter on PATH: uv must be told the matrix version."""
    checked = 0
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in _split_jobs(workflow.read_text()).items():
            if not re.search(r"^    strategy:$", job, flags=re.MULTILINE):
                continue
            checked += 1
            env = re.search(r"^    env:\n((?:      .*\n|\n)*)", job, flags=re.MULTILINE)
            assert env, f"{workflow.name}:{name} has no job-level env"
            assert "      UV_PYTHON: ${{ matrix.python-version }}\n" in env.group(1), f"{workflow.name}:{name}"
    assert checked >= len(PYTHON_JOBS)


def test_lower_bounds_job_runs_every_tested_version():
    """The declared floors must install and pass on every tested Python, 3.15 included (no wheel below them)."""
    job = _split_jobs((WORKFLOWS / "upper-bounds.yml").read_text())["lower-bounds"]
    assert set(re.findall(r"python-version: '(3\.\d+)'", job)) == TESTED
    assert "      UV_PYTHON: ${{ matrix.python-version }}\n" in job


SDIST_ONLY = {"python-baseconv", "svix-ksuid"}


def test_lower_bounds_job_refuses_to_build_from_source():
    """A floor without a wheel must fail the job: runners have compilers, so a source build would pass silently."""
    job = _split_jobs((WORKFLOWS / "upper-bounds.yml").read_text())["lower-bounds"]
    install = re.search(r"uv sync[^\n]*\n(?:\s+--[^\n]*\n)*", job).group()
    assert re.search(r"--no-build(?![-\w])", install)
    assert set(re.findall(r"--no-binary-package (\S+)", install)) == SDIST_ONLY
    assert "--no-build-package" not in install


def test_lower_bounds_job_never_syncs_again_after_the_install():
    """A `uv run` in a test would re-resolve and upgrade the lowest-direct environment in the middle of the suite."""
    job = _split_jobs((WORKFLOWS / "upper-bounds.yml").read_text())["lower-bounds"]
    assert "      UV_NO_SYNC: '1'\n" in job
