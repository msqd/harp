"""The generator collects the models of a package: a module it cannot import is a failure, not a missing type."""

import subprocess
import sys
from pathlib import Path

import pytest

import harp_apps
from tools.typescript import collect_models, generate_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
BROKEN = "raise RuntimeError('cannot import me')\n"
#: A module may leave the interpreter instead of failing, which would end the run as a success.
EXITING = ("raise SystemExit\n", "raise SystemExit(0)\n", "raise SystemExit('cannot import me')\n")
SKIPPED = (
    "tests/broken.py",
    "node_modules/broken.py",
    "docs/examples/broken.py",
    "migrations/env.py",
    "__main__.py",
)


@pytest.fixture
def fixture_app(tmp_path, monkeypatch):
    """Writes the files of an application ``harp_apps.<name>`` in a temporary tree and returns its name."""
    name = f"fixture_{tmp_path.name}"
    root = tmp_path / "harp_apps"
    monkeypatch.setattr("tools.typescript.ROOT_DIR", str(tmp_path))
    monkeypatch.setattr(harp_apps, "__path__", [*harp_apps.__path__, str(root)])

    def write(files):
        for filename, content in {"__init__.py": "", **files}.items():
            path = root / name / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        return name

    yield write

    for module in [m for m in sys.modules if m.startswith(f"harp_apps.{name}")]:
        del sys.modules[module]


@pytest.mark.parametrize("filename", ["broken.py", "sub/__init__.py"])
def test_a_module_failing_to_import_is_named(fixture_app, filename):
    name = fixture_app({filename: BROKEN})
    module = filename.removesuffix("/__init__.py").removesuffix(".py")

    with pytest.raises(ImportError, match=rf"harp_apps\.{name}\.{module}\b") as failure:
        collect_models(name)

    assert "cannot import me" in str(failure.value.__cause__)


@pytest.mark.parametrize("content", EXITING)
def test_a_module_exiting_on_import_is_named(fixture_app, content):
    name = fixture_app({"broken.py": content})

    with pytest.raises(ImportError, match=rf"harp_apps\.{name}\.broken: SystemExit") as failure:
        collect_models(name)

    assert isinstance(failure.value.__cause__, SystemExit)


def test_modules_that_are_not_meant_to_be_imported_are_skipped(fixture_app):
    model = "from pydantic import BaseModel\n\n\nclass Kept(BaseModel):\n    a: int\n"
    name = fixture_app({"models.py": model, **{filename: BROKEN for filename in SKIPPED}})

    assert [model.__name__ for model in collect_models(name)] == ["Kept"]


def test_a_model_imported_from_another_module_is_emitted_once(fixture_app):
    model = "from pydantic import BaseModel\n\n\nclass Shared(BaseModel):\n    a: int\n"
    name = fixture_app({"models.py": model})
    fixture_app({"other.py": f"from harp_apps.{name}.models import Shared\n"})

    assert [model.__name__ for model in collect_models(name)] == ["Shared"]


@pytest.mark.parametrize("content", [BROKEN, "raise SystemExit(0)\n"])
def test_the_generation_script_exits_with_an_error_naming_the_module(tmp_path, content):
    """The dashboard is the first application generated, so nothing is written before the failure."""
    root = tmp_path / "dashboard"
    root.mkdir()
    (root / "broken_fixture.py").write_text(content)
    (tmp_path / "harp_apps" / "dashboard").mkdir(parents=True)
    (tmp_path / "harp_apps" / "dashboard" / "broken_fixture.py").write_text(content)

    program = "\n".join(
        (
            "import runpy, sys",
            f"sys.path.insert(0, {str(REPO_ROOT)!r})",
            "import harp_apps.dashboard, tools.typescript",
            f"harp_apps.dashboard.__path__.append({str(root)!r})",
            f"tools.typescript.ROOT_DIR = {str(tmp_path)!r}",
            f"runpy.run_path({str(REPO_ROOT / 'bin' / 'generate_ts_types')!r}, run_name='__main__')",
        )
    )
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, cwd=REPO_ROOT)

    assert result.returncode != 0
    assert "harp_apps.dashboard.broken_fixture" in result.stderr


def test_generic_and_nested_models_are_defined_once(fixture_app):
    models = """
from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Item(BaseModel):
    a: int


class Page(BaseModel, Generic[T]):
    items: list[T]


class Listing(BaseModel):
    first: Page[Item]
    second: Page[Item]
    item: Item
"""
    name = fixture_app({"models.py": models})

    definitions = generate_schema(collect_models(name))["$defs"]

    assert sorted(definitions) == ["Item", "Listing", "Page", "Page_Item_"]


def test_two_applications_can_each_name_a_model_alike(fixture_app, tmp_path):
    model = "from pydantic import BaseModel\n\n\nclass Alike(BaseModel):\n    {field}: int\n"
    first = fixture_app({"models.py": model.format(field="a")})
    second = f"{first}_second"
    (tmp_path / "harp_apps" / second).mkdir()
    (tmp_path / "harp_apps" / second / "__init__.py").write_text("")
    (tmp_path / "harp_apps" / second / "models.py").write_text(model.format(field="b"))

    definitions = [generate_schema(collect_models(name))["$defs"] for name in (first, second)]

    assert [list(defs["Alike"]["properties"]) for defs in definitions] == [["a"], ["b"]]
