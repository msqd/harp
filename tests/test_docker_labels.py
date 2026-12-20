"""The OCI labels of the Docker image: ``bin/docker_labels.py``."""

import importlib.util
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("docker_labels", ROOT / "bin" / "docker_labels.py")
docker_labels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docker_labels)

SHA = "0123456789abcdef0123456789abcdef01234567"
CREATED = "2026-12-20T10:00:00Z"
PREFIX = "org.opencontainers.image."


def labels(version="0.15.0"):
    return docker_labels.labels(version, SHA, CREATED, "msqd/harp")


def test_image_carries_every_label_of_the_issue():
    assert {key.removeprefix(PREFIX) for key in labels()} == {
        "title",
        "description",
        "source",
        "url",
        "documentation",
        "licenses",
        "version",
        "revision",
        "created",
        "vendor",
    }


def test_labels_are_in_the_oci_namespace():
    assert all(key.startswith(PREFIX) for key in labels())


def test_version_revision_created_and_licence():
    result = labels("0.9-git")
    assert result[PREFIX + "version"] == "0.9-git"
    assert result[PREFIX + "revision"] == SHA
    assert result[PREFIX + "created"] == CREATED
    assert result[PREFIX + "licenses"] == "LGPL-3.0-or-later"


def test_source_points_at_the_repository():
    assert labels()[PREFIX + "source"] == "https://github.com/msqd/harp"


def test_labels_equal_the_pyproject_values():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    result = labels()
    assert result[PREFIX + "description"] == project["description"]
    assert result[PREFIX + "url"] == project["urls"]["Homepage"]
    assert result[PREFIX + "documentation"] == project["urls"]["Documentation"]
    assert result[PREFIX + "licenses"] == project["license"]


def test_title_is_harp():
    assert labels()[PREFIX + "title"] == "HARP"


def test_unknown_command_prints_usage(capsys):
    with pytest.raises(SystemExit) as exit:
        docker_labels.main(["frobnicate"])
    assert "Usage" in str(exit.value)


def test_missing_is_empty_when_image_carries_the_labels():
    assert docker_labels.missing(labels(), labels()) == []


def test_missing_names_absent_and_wrong_labels():
    actual = {**labels(), PREFIX + "revision": "other"}
    del actual[PREFIX + "title"]
    assert docker_labels.missing(actual, labels()) == [PREFIX + "title", PREFIX + "revision"]


def test_missing_treats_unlabelled_image_as_all_missing():
    assert docker_labels.missing(None, labels()) == list(labels())


def test_check_accepts_any_created_timestamp():
    actual = {**labels(), PREFIX + "created": "2027-01-01T00:00:00Z"}
    assert docker_labels.check(actual, "0.15.0", SHA, "msqd/harp") == []


def test_check_reports_every_label_of_an_unlabelled_image():
    assert docker_labels.check(None, "0.15.0", SHA, "msqd/harp") == list(labels())


def test_check_reports_an_unparsable_created():
    actual = {**labels(), PREFIX + "created": "soon"}
    assert docker_labels.check(actual, "0.15.0", SHA, "msqd/harp") == [PREFIX + "created"]


@pytest.mark.parametrize("created", ["yesterday", ""])
def test_created_must_be_a_timestamp(created):
    with pytest.raises(ValueError):
        docker_labels.labels("0.15.0", SHA, created, "msqd/harp")
