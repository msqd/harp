# Configuration file for the Sphinx documentation builder.

import builtins
import os
import sys
from datetime import datetime
from pathlib import Path

builtins.__sphinx__ = True

sys.path.insert(0, os.path.abspath(".."))

from docs._extensions.pending_changelog import render_pending_changelog  # noqa: E402
from docs._extensions.version_title import chart_version, docs_version, git_tags, project_version  # noqa: E402

project = "HARP"

first_year, current_year = 2023, datetime.now().year
author = "Romain Dorgueil"
copyright = f"{current_year}, {author}"
if current_year > first_year:
    copyright = str(first_year) + "-" + copyright


READTHEDOCS_VERSION = os.environ.get("READTHEDOCS_VERSION")

_root = Path("..").resolve()
_docs_version = docs_version(project_version(_root), git_tags(_root), READTHEDOCS_VERSION)
version = release = _docs_version.title

# Helm chart versions are plain release numbers, unlike the title version.
rst_prolog = f".. |chart_version| replace:: {chart_version(project_version(_root), git_tags(_root))}"


render_pending_changelog(Path("..").resolve())

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.coverage",
    "sphinx.ext.graphviz",
    "sphinx.ext.ifconfig",
    "sphinx.ext.inheritance_diagram",
    "sphinx.ext.intersphinx",
    "sphinx.ext.todo",
    "sphinx.ext.viewcode",
    "sphinx_click",
    "sphinx_copybutton",
    "sphinx_design",
    "sphinx_sitemap",
    "sphinx_tags",
    "sphinxcontrib.jquery",
    "docs._extensions.autodoc_generics",
    "docs._extensions.issue_links",
    "docs._extensions.jsonschema",
    "docs._extensions.services",
]

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store", "_quicktoc.rst"]

root_doc = "index"

html_title = project + " " + version
html_theme = "makersquad"
html_static_path = ["_static"]
html_theme_options = {
    "charte_site": "harp",
    "charte_name": "HARP",
    "charte_start_year": 2023,
    "charte_blurb": "HARP, the HTTP API Runtime Proxy.",
    "charte_social": [
        {"label": "GitHub", "href": "https://github.com/msqd/harp", "external": True},
        {
            "label": "Website",
            "href": "https://www.harp-project.net/?utm_source=docs&utm_medium=footer",
            "external": True,
        },
    ],
    "logo": {"image_light": "logo.svg", "image_dark": "logo-dark.svg", "text": None, "alt_text": "HARP"},
    "use_edit_page_button": True,
}
html_context = {
    "github_user": "msqd",
    "github_repo": "harp",
    "github_version": _docs_version.source_branch,
    "doc_path": "docs",
}
html_favicon = "favicon.ico"
html_js_files = [
    "js/links-target-blank.js",
    ("https://www.googletagmanager.com/gtag/js?id=G-N70DVZ38R7", {"async": "async"}),
    "js/analytics.js",
]
html_css_files = ["css/harp.css"]

html_baseurl = os.getenv("READTHEDOCS_CANONICAL_URL", "/")
# the canonical url already carries the language and version
sitemap_url_scheme = "{link}"


todo_include_todos = True
html_show_sphinx = False

tags_create_tags = True
tags_create_badges = True
tags_badge_colors = {"events": "primary"}
tags_page_title = "With tags"

autodoc_typehints = "description"
autodoc_member_order = "groupwise"
autodoc_default_flags = ["members", "undoc-members", "show-inheritance"]
autodoc_class_signature = "separated"

autoclass_content = "both"
add_module_names = False
pygments_style = "sphinx"
graphviz_output_format = "svg"

inheritance_graph_attrs = {
    "rankdir": "TB",
    "size": '"8.0, 12.0"',
    "fontsize": 14,
    "ratio": "compress",
}
# Sphinx writes edges base -> derived; UML wants the empty triangle at the parent.
inheritance_edge_attrs = {
    "dir": "back",
    "arrowtail": "empty",
    "arrowhead": "none",
    "color": "dimgray",
    "style": '"setlinewidth(0.5)"',
}

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "structlog": ("https://www.structlog.org/en/stable", None),
    "whistle": ("https://python-whistle.readthedocs.io/latest", None),
    "redis": ("https://redis.readthedocs.io/en/stable", None),
}

ALGOLIA_APIKEY = os.getenv("ALGOLIA_APIKEY")
if ALGOLIA_APIKEY and READTHEDOCS_VERSION == "latest":
    extensions.append("sphinx_docsearch")
    docsearch_app_id = "ZPR2CBYLG3"
    docsearch_api_key = ALGOLIA_APIKEY
    docsearch_index_name = "harp-proxy"
