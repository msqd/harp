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
from datetime import datetime, timezone

PREFIX = "org.opencontainers.image."
LICENSE = "LGPL-3.0-or-later"


def labels(version: str, revision: str, created: str, repository: str) -> dict[str, str]:
    datetime.fromisoformat(created)
    source = f"https://github.com/{repository}"
    values = {
        "title": "HARP Proxy",
        "description": "API runtime proxy: reliability, performance, security and observability for your APIs",
        "source": source,
        "url": "https://harp-project.net",
        "documentation": "https://docs.harp-project.net/en/latest/",
        "licenses": LICENSE,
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


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "labels":
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for key, value in labels(*args[:2], created, args[2]).items():
            print(f"{key}={value}")
    else:
        image, *rest = args
        wrong = check(inspect_labels(image), *rest)
        if wrong:
            sys.exit(f"failed: {image} lacks or mislabels {', '.join(wrong)}")
        print(f"ok: {image} carries the OCI labels")
