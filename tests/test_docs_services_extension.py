"""The `autoservices` directive renders each service of a services file, without warning."""

import io
import os
from pathlib import Path

import pytest
from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace

SERVICES = """
services:
  - name: "demo.router"
    description: "Router of the demo."
    type: http_router.Router
    arguments:
      trim_last_slash: true
  - name: "demo.controller"
    description: "Controller of the demo."
    type: harp_apps.dashboard.controllers.DashboardController
    arguments:
      router: !ref demo.router
"""


def build(tmp_path: Path) -> tuple[str, str]:
    (tmp_path / "services.yml").write_text(SERVICES)
    (tmp_path / "conf.py").write_text('extensions = ["sphinx.ext.autodoc", "docs._extensions.services"]\n')
    (tmp_path / "index.rst").write_text("Demo\n====\n\n.. autoservices:: demo.pkg\n   :file: services.yml\n")
    warnings = io.StringIO()
    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        with docutils_namespace():
            app = Sphinx(
                str(tmp_path),
                str(tmp_path),
                str(tmp_path / "_out"),
                str(tmp_path / "_doctrees"),
                "text",
                warning=warnings,
            )
            app.build()
    finally:
        os.chdir(cwd)
    return (tmp_path / "_out" / "index.txt").read_text(), warnings.getvalue()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("docs"))


def test_each_service_is_rendered(built):
    text, _ = built
    assert "service demo.router -> http_router.Router" in text
    assert "service demo.controller -> harp_apps.dashboard.controllers.DashboardController" in text
    assert "Router of the demo." in text


def test_collection_docstring_is_not_rendered(built):
    text, _ = built
    assert "Final class" not in text


def test_no_warning(built):
    _, warnings = built
    assert warnings == ""
