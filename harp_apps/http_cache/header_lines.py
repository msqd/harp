"""
Keeps the lines of a repeated response header through hishel.

hishel is handed one text per header name, the lines joined with ``", "`` by httpx, and keeps it as a list of one. It
reads that text (``Cache-Control``, ``Vary``), so it is left as it is. A joined ``Set-Cookie`` cannot be cut back at its
commas (RFC 9110 §5.3): where to cut each text is noted in a header of its own, which follows the response into the cache
entry and never leaves HARP. The note holds a checksum of the text: a ``304`` that replaced the header must not be cut
where the stored one was.
"""

from zlib import crc32

PREFIX = "x-harp-lines-"
SEPARATOR = ", "


def remember_lines(headers, lines: list[tuple[str, str]]) -> None:
    """Note in ``headers``, hishel's, where the lines of every name sent more than once end.

    The notes are HARP's alone: a header the upstream sends under their prefix is dropped, not read as one.
    """
    for name in [name for name in headers if name.startswith(PREFIX)]:
        del headers[name]
    repeated: dict[str, list[str]] = {}
    for name, value in lines:
        repeated.setdefault(name.lower(), []).append(value)
    for name, values in repeated.items():
        if len(values) > 1 and name in headers:
            headers[PREFIX + name] = " ".join(map(str, [_checksum(headers[name]), *map(len, values)]))


def restore_lines(headers) -> list[tuple[str, str]]:
    """The header lines to send for ``headers``, hishel's: the noted names are cut back, the notes left out."""
    lines = []
    for name, value in headers.items():
        if name.startswith(PREFIX):
            continue
        lines += [(name, line) for line in _cut(value, headers.get(PREFIX + name))]
    return lines


def drop_orphan_notes(headers) -> None:
    """Forget the notes about names that are no longer there, so nothing about them reaches the storage."""
    for name in [name for name in headers if name.startswith(PREFIX)]:
        if name.removeprefix(PREFIX) not in headers:
            del headers[name]


def _checksum(value: str) -> int:
    return crc32(value.encode("utf-8", "surrogateescape"))


def _cut(value: str, note: str | None) -> list[str]:
    """``value`` as the lines the note describes, or whole if they do not make it up or the note cannot be read."""
    if note is None:
        return [value]
    try:
        checksum, *sizes = map(int, note.split())
    except ValueError:
        return [value]
    if checksum != _checksum(value):
        return [value]
    lines, start = [], 0
    for size in sizes:
        lines.append(value[start : start + size])
        start += size + len(SEPARATOR)
    return lines if SEPARATOR.join(lines) == value else [value]
