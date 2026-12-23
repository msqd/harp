#!/usr/bin/env python3
"""Prints the release-dependent Artifact Hub annotations of the chart, as the lines to append to the `annotations:` block
of its Chart.yaml (indented, each value a JSON string, which YAML reads as is). Standard library only: the release job
has no project environment.

Usage: bin/artifacthub_annotations.py <changelog.rst, or "-" when there is none> <image> [<image>...]
"""

import json
import re
import sys
from pathlib import Path

ISSUES = "https://github.com/msqd/harp/issues"

# Sections of docs/changelogs/X.Y.Z.rst (the towncrier types of pyproject.toml) to Artifact Hub's kinds.
KINDS = {
    "Important Changes": "changed",
    "Added": "added",
    "Changed": "changed",
    "Fixed": "fixed",
    "Security": "security",
    "Removed": "removed",
    "Tooling": "changed",
}


def changes(changelog: str) -> list[dict]:
    """One entry per bullet of the changelog, in file order, linked to the issues it names."""
    bullets, kind = [], None
    for line in changelog.splitlines():
        if line.startswith("- "):
            bullets.append([kind, line[2:].strip()])
        elif line.startswith("  ") and bullets:
            bullets[-1][1] += " " + line.strip()
        elif line.strip() and not line.startswith(("=", ":")):
            kind = KINDS.get(line.strip())
    result = []
    for kind, text in bullets:
        if kind is None:
            continue
        entry = {"kind": kind, "description": text.replace("``", "`")}
        numbers = re.findall(r"#(\d+)", text)
        if numbers:
            entry["links"] = [{"name": f"#{number}", "url": f"{ISSUES}/{number}"} for number in numbers]
        result.append(entry)
    return result


def annotations(changelog: str | None, images: list[str]) -> dict[str, str]:
    result = {"artifacthub.io/images": json.dumps([{"name": image.split(":")[0], "image": image} for image in images])}
    if changelog is not None:
        entries = changes(changelog)
        result["artifacthub.io/changes"] = json.dumps(entries)
        result["artifacthub.io/containsSecurityUpdates"] = str(any(e["kind"] == "security" for e in entries)).lower()
    return result


def render(values: dict[str, str]) -> str:
    return "".join(f"  {key}: {json.dumps(value)}\n" for key, value in values.items())


if __name__ == "__main__":
    source, *images = sys.argv[1:]
    sys.stdout.write(render(annotations(None if source == "-" else Path(source).read_text(), images)))
