"""``bin/package_helm_chart`` writes the release-dependent Artifact Hub annotations into the chart it packages."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "bin" / "package_helm_chart"

spec = importlib.util.spec_from_file_location("artifacthub_annotations", ROOT / "bin" / "artifacthub_annotations.py")
artifacthub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(artifacthub)

CHANGELOG = """\
Version 9.9.9 (2026-01-01)
==========================

Important Changes
:::::::::::::::::

- A breaking change. (#10)

Added
:::::

- A feature with ``code``. (#11)
- A second feature,
  wrapped on two lines. (#12) (#13)

Changed
:::::::

- A change.

Fixed
:::::

- A fix. (#14)

Security
::::::::

- A fixed vulnerability. (#15)

Removed
:::::::

- A removal. (#16)

Tooling
:::::::

- A tooling change. (#17)
"""

IMAGES = ["makersquad/harp-proxy:9.9.9", "postgres:18.0-trixie"]


def test_every_changelog_entry_is_an_artifact_hub_change_of_the_mapped_kind():
    entries = artifacthub.changes(CHANGELOG)
    assert [(entry["kind"], entry["description"]) for entry in entries] == [
        ("changed", "A breaking change. (#10)"),
        ("added", "A feature with `code`. (#11)"),
        ("added", "A second feature, wrapped on two lines. (#12) (#13)"),
        ("changed", "A change."),
        ("fixed", "A fix. (#14)"),
        ("security", "A fixed vulnerability. (#15)"),
        ("removed", "A removal. (#16)"),
        ("changed", "A tooling change. (#17)"),
    ]


def test_changes_link_the_issues_they_name():
    entries = artifacthub.changes(CHANGELOG)
    assert entries[2]["links"] == [
        {"name": "#12", "url": "https://github.com/msqd/harp/issues/12"},
        {"name": "#13", "url": "https://github.com/msqd/harp/issues/13"},
    ]
    assert "links" not in entries[3]


def test_a_security_section_flags_the_security_updates():
    assert artifacthub.annotations(CHANGELOG, IMAGES)["artifacthub.io/containsSecurityUpdates"] == "true"


def test_no_security_section_flags_no_security_updates():
    without = CHANGELOG.replace("Security\n::::::::\n\n- A fixed vulnerability. (#15)\n\n", "")
    assert artifacthub.annotations(without, IMAGES)["artifacthub.io/containsSecurityUpdates"] == "false"


def test_the_images_are_listed_for_the_security_report():
    images = json.loads(artifacthub.annotations(CHANGELOG, IMAGES)["artifacthub.io/images"])
    assert [image["image"] for image in images] == IMAGES


def test_without_a_changelog_the_chart_carries_no_changes():
    assert set(artifacthub.annotations(None, IMAGES)) == {"artifacthub.io/images"}


requires_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")


def package(version, tmp_path):
    result = subprocess.run([PACKAGE, version, tmp_path], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    shown = subprocess.run(
        ["helm", "show", "chart", tmp_path / f"harp-proxy-{version}.tgz"], capture_output=True, text=True, check=True
    )
    return yaml.safe_load(shown.stdout)


@requires_helm
def test_packaged_chart_of_a_release_carries_its_images_and_changes(tmp_path):
    annotations = package("0.14.1", tmp_path)["annotations"]
    images = [image["image"] for image in yaml.safe_load(annotations["artifacthub.io/images"])]
    values = yaml.safe_load((ROOT / "misc/helm/charts/harp-proxy/values.yaml").read_text())["postgresql"]["image"]
    assert images == ["makersquad/harp-proxy:0.14.1", f"postgres:{values['tag']}"]
    (change,) = yaml.safe_load(annotations["artifacthub.io/changes"])
    assert change["kind"] == "fixed"
    assert annotations["artifacthub.io/containsSecurityUpdates"] == "false"
    assert annotations["artifacthub.io/license"]
    assert annotations["artifacthub.io/links"]


@requires_helm
def test_packaged_chart_without_a_changelog_has_images_only(tmp_path):
    annotations = package("0.0.0-ci", tmp_path)["annotations"]
    assert "artifacthub.io/images" in annotations
    assert "artifacthub.io/changes" not in annotations


@requires_helm
@pytest.mark.parametrize("version", ["0.15.0-rc1", "0.15.0-beta1", "0.15.0-alpha1"])
def test_a_pre_release_packages_without_changes(version, tmp_path):
    annotations = package(version, tmp_path)["annotations"]
    assert "artifacthub.io/images" in annotations
    assert "artifacthub.io/changes" not in annotations


@requires_helm
def test_a_release_version_without_its_changelog_fails_packaging(tmp_path):
    result = subprocess.run([PACKAGE, "99.0.0", tmp_path], capture_output=True, text=True)
    assert result.returncode != 0
    assert "docs/changelogs/99.0.0.rst" in result.stderr
    assert not list(tmp_path.glob("*.tgz"))


@requires_helm
def test_packaging_leaves_the_source_chart_untouched(tmp_path):
    chart = ROOT / "misc/helm/charts/harp-proxy/Chart.yaml"
    before = chart.read_text()
    package("0.14.1", tmp_path)
    assert chart.read_text() == before


DIGEST = "sha256:" + "cd" * 32


def packaged_image(version, tmp_path, *arguments):
    result = subprocess.run([PACKAGE, version, tmp_path, *arguments], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    rendered = subprocess.run(
        ["helm", "template", "harp", tmp_path / f"harp-proxy-{version}.tgz"], capture_output=True, text=True, check=True
    )
    return next(line.split("image:")[1].strip(' "') for line in rendered.stdout.splitlines() if "makersquad/" in line)


@requires_helm
def test_packaged_chart_pins_the_image_by_the_digest_it_is_given(tmp_path):
    assert packaged_image("0.14.1", tmp_path, DIGEST) == f"makersquad/harp-proxy:0.14.1@{DIGEST}"


@requires_helm
@pytest.mark.parametrize("arguments", [[], [""]], ids=["absent", "empty"])
def test_packaged_chart_without_a_digest_is_tag_only(arguments, tmp_path):
    assert packaged_image("0.0.0-ci", tmp_path, *arguments) == "makersquad/harp-proxy:0.0.0-ci"


@requires_helm
@pytest.mark.parametrize("digest", ["latest", "sha256:abc", "sha256:" + "CD" * 32])
def test_a_malformed_digest_fails_packaging(digest, tmp_path):
    result = subprocess.run([PACKAGE, "0.0.0-ci", tmp_path, digest], capture_output=True, text=True)
    assert result.returncode != 0
    assert "digest" in result.stderr
    assert not list(tmp_path.glob("*.tgz"))


@requires_helm
def test_packaging_with_a_digest_leaves_the_source_values_untouched(tmp_path):
    values = ROOT / "misc/helm/charts/harp-proxy/values.yaml"
    before = values.read_text()
    packaged_image("0.14.1", tmp_path, DIGEST)
    assert values.read_text() == before
