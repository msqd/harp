"""The API reference generator writes short diagram class names and short submodule labels."""

import importlib
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "bin" / "generate_apidoc"


@pytest.fixture
def generator():
    loader = SourceFileLoader("generate_apidoc", str(SCRIPT))
    module = module_from_spec(spec_from_loader("generate_apidoc", loader))
    loader.exec_module(module)
    return module


@pytest.fixture
def generated(generator, tmp_path, monkeypatch):
    package = tmp_path / "pkgdemo"
    (package / "sub").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "adapters.py").write_text("")
    (package / "titled.py").write_text('__title__ = "Fancy"\n')
    (package / "sub" / "__init__.py").write_text("")
    (package / "sub" / "leaf.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["generate_apidoc"])
    out = tmp_path / "out"
    out.mkdir()
    generator.generate_doc(generator.parse_module(importlib.import_module("pkgdemo")), root=str(out))
    return out


def test_inheritance_diagram_uses_short_names(generated):
    assert (
        "    .. inheritance-diagram:: pkgdemo.adapters\n        :parts: 1\n"
        in (generated / "pkgdemo.adapters.rst").read_text()
    )


def test_submodules_are_listed_with_their_last_part_only(generated):
    toctree = (generated / "pkgdemo.rst").read_text()
    assert "    .adapters <pkgdemo.adapters>\n" in toctree
    assert "    .sub <pkgdemo.sub>\n" in toctree


def test_nested_submodule_label_is_its_last_part(generated):
    assert "    .leaf <pkgdemo.sub.leaf>\n" in (generated / "pkgdemo.sub.rst").read_text()


def head(path):
    return path.read_text().split("\n\n.. automodule::")[0]


def test_title_is_the_dotted_last_part_with_the_full_path_below(generated):
    assert head(generated / "pkgdemo.adapters.rst") == (
        ".adapters\n=========\n\n.. rst-class:: module-path\n\n``pkgdemo.adapters``"
    )


def test_nested_module_title_is_its_dotted_last_part(generated):
    assert head(generated / "pkgdemo.sub.leaf.rst").startswith(".leaf\n=====\n")


def test_declared_title_moves_below_the_path(generated):
    assert head(generated / "pkgdemo.titled.rst") == (
        ".titled\n=======\n\n.. rst-class:: module-path\n\n``pkgdemo.titled`` \u2013 Fancy"
    )


def test_root_package_keeps_its_name_and_has_no_path_line(generated):
    assert head(generated / "pkgdemo.rst") == "pkgdemo\n======="


def test_root_package_declared_title_is_the_subtitle(generated, tmp_path):
    (tmp_path / "pkgdemo" / "__init__.py").write_text('__title__ = "Demo"\n')
    for name in [m for m in sys.modules if m.startswith("pkgdemo")]:
        del sys.modules[name]
    loader = SourceFileLoader("generate_apidoc2", str(SCRIPT))
    module = module_from_spec(spec_from_loader("generate_apidoc2", loader))
    loader.exec_module(module)
    out = tmp_path / "out2"
    out.mkdir()
    module.generate_doc(module.parse_module(importlib.import_module("pkgdemo")), root=str(out))
    assert head(out / "pkgdemo.rst") == "pkgdemo\n=======\n\n.. rst-class:: module-path\n\nDemo"
