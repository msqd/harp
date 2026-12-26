"""The project URLs listed on PyPI send readers to the stable docs and to the other ways to get HARP."""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
URLS = PROJECT["urls"]


@pytest.mark.parametrize("name", ["Documentation", "Changelog"])
def test_docs_urls_point_at_stable(name):
    assert URLS[name].startswith("https://docs.harp-project.net/en/stable/")


def test_container_and_security_urls_are_listed():
    assert URLS["Docker image"] == "https://hub.docker.com/r/makersquad/harp-proxy"
    assert URLS["Helm chart"] == "https://artifacthub.io/packages/helm/harp/harp-proxy"
    assert URLS["Security"] == "https://github.com/msqd/harp/blob/main/SECURITY.md"


def test_readme_links_point_at_stable():
    assert "/en/latest/" not in (ROOT / PROJECT["readme"]).read_text()


def test_readme_is_markdown():
    """PyPI stopped rendering the reStructuredText descriptions of new uploads (pypi/warehouse#21101)."""
    assert PROJECT["readme"] == "README.md"


def relative_targets(markdown):
    """The links and images of a Markdown text that are neither absolute URLs nor anchors."""
    prose = re.sub(r"^[ \t]*(```|~~~).*?^[ \t]*\1|`[^`\n]*`", "", markdown, flags=re.DOTALL | re.MULTILINE)
    targets = [
        *re.findall(r"\]\(([^)\s]+)", prose),  # [text](target)
        *re.findall(r"^ {0,3}\[[^\]^]+\]:\s*<?([^>\s]+)", prose, flags=re.MULTILINE),  # [label]: target
        *re.findall(r"""\b(?:src|href)=["']([^"']*)""", prose),  # HTML
    ]
    return [target for target in targets if not target.startswith(("https://", "#"))]


@pytest.mark.parametrize(
    "markdown",
    [
        "[licence](LICENSE.rst)",
        "![figure](docs/figure.svg)",
        "[licence][1]\n\n[1]: LICENSE.rst",
        '<img alt="figure" src="docs/figure.svg">',
        "<img src='docs/figure.svg'/>",
        '<a href="LICENSE.rst">licence</a>',
    ],
)
def test_relative_targets_are_found(markdown):
    assert len(relative_targets(markdown)) == 1


@pytest.mark.parametrize(
    "markdown",
    [
        "[site](https://example.com/)",
        "[site][1]\n\n[1]: https://example.com/",
        '<img src="https://example.com/figure.svg">',
        "[limits](#limits)",
        "```bash\n[licence](LICENSE.rst)\n```",
        '~~~html\n<img src="figure.svg">\n~~~',
        "- item:\n\n  ```\n  [1]: LICENSE.rst\n  ```",
        "write `[text](target)` to link",
    ],
)
def test_absolute_urls_anchors_and_code_are_accepted(markdown):
    assert relative_targets(markdown) == []


def test_readme_links_and_images_are_absolute():
    """PyPI shows the README outside the repository: a relative link or image does not resolve there."""
    readme = (ROOT / PROJECT["readme"]).read_text()

    assert "](https://" in readme
    assert relative_targets(readme) == []
