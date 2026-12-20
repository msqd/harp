"""The project URLs listed on PyPI send readers to the stable docs and to the other ways to get HARP."""

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
URLS = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["urls"]


@pytest.mark.parametrize("name", ["Documentation", "Changelog"])
def test_docs_urls_point_at_stable(name):
    assert URLS[name].startswith("https://docs.harp-project.net/en/stable/")


def test_container_and_security_urls_are_listed():
    assert URLS["Docker image"] == "https://hub.docker.com/r/makersquad/harp-proxy"
    assert URLS["Helm chart"] == "https://artifacthub.io/packages/helm/harp/harp-proxy"
    assert URLS["Security"] == "https://github.com/msqd/harp/blob/main/SECURITY.md"


def test_readme_links_point_at_stable():
    assert "/en/latest/" not in (ROOT / "README.rst").read_text()
