import codecs
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

import pytest

from harp.config.asdict import asdict
from harp.errors import ConfigurationFileError
from harp_apps.dashboard.settings import BasicAuthSettings, DashboardSettings


def test_defaults():
    assert asdict(DashboardSettings()) == {}

    assert asdict(DashboardSettings(), verbose=True) == {
        "auth": None,
        "devserver": {"enabled": True, "port": None},
        "enabled": True,
        "host": "[::]",
        "metrics_port": None,
        "port": 4080,
        "public_url": None,
    }


def test_basic_auth_defaults():
    assert asdict(BasicAuthSettings()) == {"type": "basic"}
    assert asdict(BasicAuthSettings(), verbose=True) == {
        "algorithm": "pbkdf2_sha256",
        "type": "basic",
        "users": {},
    }


def test_basic_auth_userlist():
    settings = BasicAuthSettings.from_dict({"users": {"john": "foo", "jane": "bar"}})
    assert asdict(settings, secure=False) == {
        "type": "basic",
        "users": {"jane": {"password": "bar"}, "john": {"password": "foo"}},
    }

    assert asdict(settings, verbose=True, secure=False) == {
        "algorithm": "pbkdf2_sha256",
        "type": "basic",
        "users": {"jane": {"password": "bar"}, "john": {"password": "foo"}},
    }


def test_basic_auth_userlist_fromfile():
    with NamedTemporaryFile("w", suffix=".yml", delete=False) as f:
        f.write("john: foo\njane: bar\n")
        f.flush()

        assert asdict(
            BasicAuthSettings.from_dict({"users": {"fromFile": f.name}, "algorithm": "plain"}), secure=False
        ) == {
            "algorithm": "plaintext",
            "type": "basic",
            "users": {"jane": {"password": "bar"}, "john": {"password": "foo"}},
        }


@pytest.mark.subprocess
def test_basic_auth_userlist_fromfile_is_read_as_utf8_whatever_the_locale(tmp_path):
    users = tmp_path / "users.yml"
    users.write_text("josé: pässwörd\n", encoding="utf-8")
    root = Path(__file__).resolve().parents[3]
    code = (
        "import json, locale, sys;"
        "sys.path.insert(0, sys.argv[1]);"
        "from harp_apps.dashboard.settings import BasicAuthSettings;"
        "settings = BasicAuthSettings.from_dict({'users': {'fromFile': sys.argv[2]}});"
        "print(json.dumps([locale.getpreferredencoding(False),"
        " {name: user.password.get_secret_value() for name, user in settings.users.items()}]))"
    )

    # As in the configuration files: UTF-8 mode off, so the child decodes with the locale encoding (a Windows code
    # page, or ASCII under LC_ALL=C), not UTF-8.
    result = subprocess.run(
        [sys.executable, "-X", "utf8=0", "-c", code, str(root), str(users)],
        env={**os.environ, "LC_ALL": "C"},
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    encoding, loaded = json.loads(result.stdout)
    assert codecs.lookup(encoding).name != "utf-8", f"the child must not default to UTF-8, it uses {encoding}"
    assert loaded == {"josé": "pässwörd"}


def test_basic_auth_userlist_fromfile_that_is_not_utf8_is_refused_on_one_line(tmp_path):
    users = tmp_path / "users.yml"
    users.write_bytes("josé: ok\n".encode("latin-1"))

    with pytest.raises(ConfigurationFileError) as exc_info:
        BasicAuthSettings.from_dict({"users": {"fromFile": str(users)}})

    message = str(exc_info.value)
    assert str(users) in message
    assert "UTF-8" in message
    assert "\n" not in message


def test_no_devserver():
    settings = DashboardSettings()
    assert settings.devserver.enabled is True


def test_devserver_disable():
    settings = DashboardSettings.from_dict({"devserver": {"enabled": False}})
    assert settings.devserver.enabled is False


def test_enable_ui_deprecated():
    """Test that using the deprecated enable_ui field raises an exception."""
    with pytest.raises(ValueError) as exc_info:
        DashboardSettings.from_dict({"enable_ui": True})

    assert "enable_ui" in str(exc_info.value)
    assert "enabled" in str(exc_info.value)

    # Also test with enable_ui=False
    with pytest.raises(ValueError) as exc_info:
        DashboardSettings.from_dict({"enable_ui": False})

    assert "enable_ui" in str(exc_info.value)
