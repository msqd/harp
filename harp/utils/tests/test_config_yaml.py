import codecs
import json
import os
import subprocess
import sys
from types import ModuleType

import pytest
import yaml as pyyaml

import harp.services.references  # noqa: F401 (registers !ref/!cfg)
from harp.errors import ConfigurationFileError
from harp.services.references import LazyServiceReference, LazySettingReference
from harp.utils.config import yaml
from harp.utils.config.yaml import YAMLFile

HARP_TAGS = ("!include", "!ref", "!cfg")


def test_import_harp_leaves_pyyaml_safe_loader_untouched():
    code = (
        "import yaml, harp, harp.services.references, harp.config.builders.configuration;"
        "print([t for t in ('!include', '!ref', '!cfg') if t in yaml.SafeLoader.yaml_constructors])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


@pytest.mark.parametrize("loader", [pyyaml.SafeLoader, pyyaml.Loader, pyyaml.FullLoader])
def test_global_pyyaml_loaders_have_no_harp_tags(loader):
    for tag in HARP_TAGS:
        assert tag not in loader.yaml_constructors


def test_ref_and_cfg_tags(tmp_path):
    f = tmp_path / "a.yml"
    f.write_text("a: !ref foo\nb: !cfg bar\n")
    data = yaml.load(str(f))
    assert isinstance(data["a"], LazyServiceReference)
    assert isinstance(data["b"], LazySettingReference)


def test_include_tag(tmp_path):
    (tmp_path / "inc.yml").write_text("x: 1\n")
    f = tmp_path / "a.yml"
    f.write_text(f"a: !include {tmp_path}/inc.yml\n")
    assert yaml.load(str(f)) == {"a": {"x": 1}}


def test_included_file_uses_safe_loader(tmp_path):
    (tmp_path / "evil.yml").write_text("x: !!python/object/apply:os.getcwd []\n")
    f = tmp_path / "a.yml"
    f.write_text(f"a: !include {tmp_path}/evil.yml\n")
    with pytest.raises(pyyaml.YAMLError):
        yaml.load(str(f))


def test_config_source_supports_harp_tags(tmp_path):
    (tmp_path / "inc.yml").write_text("x: 1\n")
    f = tmp_path / "a.yml"
    f.write_text(f"a: !include {tmp_path}/inc.yml\nb: !ref foo\n")
    data = YAMLFile(str(f)).read_source()
    assert data["a"] == {"x": 1}
    assert isinstance(data["b"], LazyServiceReference)


def test_include_from_a_package_searches_every_package_path(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (second / "included.yml").write_text("found: true\n")
    package = ModuleType("split_package")
    package.__path__ = [str(first), str(second)]
    monkeypatch.setitem(sys.modules, "split_package", package)

    assert pyyaml.load("!include included.yml from split_package", Loader=yaml.Loader) == {"found": True}


@pytest.mark.subprocess
def test_config_and_included_files_are_read_as_utf8_whatever_the_locale(tmp_path):
    text = "café ☕"
    (tmp_path / "included.yml").write_text(f"text: {text}\n", encoding="utf-8")
    (tmp_path / "included.py").write_text(f"text = {text!r}\n", encoding="utf-8")
    config = tmp_path / "config.yml"
    config.write_text(
        f"text: {text}\nyml: !include {tmp_path / 'included.yml'}\npy: !include {tmp_path / 'included.py'}\n",
        encoding="utf-8",
    )
    code = (
        "import json, locale, sys;"
        "from harp.utils.config.yaml import YAMLFile;"
        "print(json.dumps([locale.getpreferredencoding(False), YAMLFile(sys.argv[1]).get_values()]))"
    )

    # Python turns its UTF-8 mode on under the C locale (PEP 540), and by default from 3.15 (PEP 686). Turned off, the
    # child decodes with the locale encoding, as under a non-UTF-8 locale or a Windows code page.
    result = subprocess.run(
        [sys.executable, "-X", "utf8=0", "-c", code, str(config)],
        env={**os.environ, "LC_ALL": "C"},
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    encoding, values = json.loads(result.stdout)
    assert codecs.lookup(encoding).name != "utf-8", f"the child must not default to UTF-8, it uses {encoding}"
    assert values == {"text": text, "yml": {"text": text}, "py": f"text = {text!r}\n"}


@pytest.mark.parametrize("offender", ["config.yml", "included.yml", "included.py"])
def test_a_file_that_is_not_utf8_is_refused_on_one_line_naming_it(tmp_path, offender):
    (tmp_path / "included.yml").write_text("text: ok\n", encoding="utf-8")
    (tmp_path / "included.py").write_text("text = 'ok'\n", encoding="utf-8")
    config = tmp_path / "config.yml"
    config.write_text(
        f"yml: !include {tmp_path / 'included.yml'}\npy: !include {tmp_path / 'included.py'}\n", encoding="utf-8"
    )
    with open(tmp_path / offender, "ab") as f:
        f.write("# café\n".encode("latin-1"))

    with pytest.raises(ConfigurationFileError) as exc_info:
        YAMLFile(str(config)).get_values()

    message = str(exc_info.value)
    assert str(tmp_path / offender) in message
    assert "UTF-8" in message
    assert "\n" not in message
