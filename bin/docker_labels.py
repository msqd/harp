#!/usr/bin/env python3
"""
OCI labels of the Docker image, one place for the development and the release image jobs.

``version`` is the tag of a release image and the branch of a ``-git`` image, ``revision`` the commit.

Usage:
    python bin/docker_labels.py labels <version> <revision> <repository>   # one ``key=value`` per line on stdout
    python bin/docker_labels.py check <image> <version> <revision> <repository>   # fails if the image lacks one
"""

import json
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

PREFIX = "org.opencontainers.image."
PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def labels(version: str, revision: str, created: str, repository: str) -> dict[str, str]:
    datetime.fromisoformat(created)  # ValueError on a bad timestamp: ``check`` relies on it
    project = tomllib.loads(PYPROJECT.read_text())["project"]
    source = f"https://github.com/{repository}"
    values = {
        "title": "HARP",
        "description": project["description"],
        "source": source,
        "url": project["urls"]["Homepage"],
        "documentation": project["urls"]["Documentation"],
        "licenses": project["license"],
        "version": version,
        "revision": revision,
        "created": created,
        "vendor": "Makersquad",
    }
    return {PREFIX + key: value for key, value in values.items()}


def missing(actual: dict[str, str] | None, expected: dict[str, str]) -> list[str]:
    """Labels of ``expected`` the image does not carry, or carries with another value."""
    actual = actual or {}
    return [key for key, value in expected.items() if actual.get(key) != value]


def inspect_labels(image: str) -> dict[str, str] | None:
    output = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{json .Config.Labels}}", image],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(output)


def check(actual: dict[str, str] | None, version: str, revision: str, repository: str) -> list[str]:
    """Labels an image lacks. Its ``created`` is the one value not known beforehand: any timestamp will do."""
    actual = actual or {}
    created = actual.get(PREFIX + "created", "")
    try:
        expected = labels(version, revision, created, repository)
    except ValueError:
        expected = labels(version, revision, "1970-01-01T00:00:00Z", repository)
    return missing(actual, expected)


def main(argv: list[str]) -> None:
    command, *args = argv
    if command == "labels":
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for key, value in labels(*args[:2], created, args[2]).items():
            print(f"{key}={value}")
    elif command == "check":
        image, *rest = args
        wrong = check(inspect_labels(image), *rest)
        if wrong:
            sys.exit(f"failed: {image} lacks or mislabels {', '.join(wrong)}")
        print(f"ok: {image} carries the OCI labels")
    else:
        sys.exit(f"unknown command {command!r}\n{__doc__}")


if __name__ == "__main__":
    main(sys.argv[1:] or [""])
