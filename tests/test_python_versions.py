"""The supported Python range: no upper cap, classifiers and CI stating the same tested versions."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())
WORKFLOW = (ROOT / ".github" / "workflows" / "cicd.yml").read_text()
TESTED = {"3.13", "3.14"}
PYTHON_JOBS = {
    "test-backend-core",
    "test-backend-apps",
    "test-backend-e2e",
    "test-backend-subprocess",
    "test-python-package",
}


def _jobs() -> dict[str, str]:
    """Workflow text split per top-level job."""
    chunks = re.split(r"^  (?=[a-z][\w-]*:\n)", WORKFLOW, flags=re.MULTILINE)
    return {chunk.split(":", 1)[0]: chunk for chunk in chunks[1:]}


def test_requires_python_has_no_upper_cap():
    assert PYPROJECT["project"]["requires-python"] == ">=3.13"


def test_classifiers_list_exactly_the_tested_versions():
    prefix = "Programming Language :: Python :: "
    classifiers = PYPROJECT["project"]["classifiers"]
    versions = {c.removeprefix(prefix) for c in classifiers if re.fullmatch(rf"{prefix}3\.\d+", c)}
    assert versions == TESTED


def test_every_python_job_runs_every_tested_version():
    jobs = _jobs()
    assert PYTHON_JOBS <= jobs.keys()
    for name in PYTHON_JOBS:
        assert set(re.findall(r"python-version: '(3\.\d+)'", jobs[name])) == TESTED, name
