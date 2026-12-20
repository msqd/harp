"""The Docker Hub page: ``misc/docker/README.dockerhub.md`` and the short description beside it."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ROOT / "misc" / "docker"
README = (DOCKER / "README.dockerhub.md").read_text()

spec = importlib.util.spec_from_file_location("docker_tags", ROOT / "bin" / "docker_tags.py")
docker_tags = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docker_tags)


def test_short_description_fits_docker_hub():
    description = (DOCKER / "dockerhub-short-description.txt").read_text().strip()
    assert 0 < len(description) <= 100
    assert "\n" not in description


def test_every_link_is_absolute_https():
    urls = re.findall(r"\]\(([^)]*)\)|<(https?:\S+?)>", README)
    targets = [a or b for a, b in urls]
    assert targets
    assert all(target.startswith("https://") or target.startswith("http://localhost") for target in targets)


def test_documented_tags_are_the_ones_the_release_pushes():
    first_of_its_line = docker_tags.docker_tags("1.2.3", ["1.2.3"])
    assert first_of_its_line == ["1.2.3", "1.2", "1", "latest"]
    for placeholder in ("X.Y.Z", "X.Y", "X", "latest"):
        assert f"| `{placeholder}` |" in README
    assert docker_tags.docker_tags("1.2.3-rc1", []) == ["1.2.3-rc1"]
    assert "| `X.Y.Z-rcN` |" in README


def test_registries_are_the_ones_the_release_pushes():
    images = docker_tags.images("1.2.3", ["1.2.3"], "msqd/harp")
    assert "makersquad/harp-proxy:1.2.3" in images
    assert "ghcr.io/msqd/harp:1.2.3" in images
    assert "makersquad/harp-proxy" in README
    assert "ghcr.io/msqd/harp" in README


def test_the_product_is_named_harp():
    assert "HARP Proxy" not in README
