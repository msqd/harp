"""Decoding of ``Content-Encoding`` that never expands more than ``step`` bytes at once.

httpx decodes each chunk whole: a few kilobytes of gzip can expand to gigabytes in memory before anything is passed on.
Here gzip and deflate (zlib) are decoded with a maximum output size per step, so a decompression bomb streams through
in constant memory. A body in any other coding (brotli, zstd, compress...), alone or in a list, is left as it is, its
whole ``Content-Encoding`` still to apply: see :func:`is_decodable`.

At most ``MAX_CODINGS`` (4) codings may be stacked in a ``Content-Encoding`` decoded here, ``identity`` included and
empty items not counted, case and spaces ignored; more is a :class:`httpx.DecodingError`, raised when the body is first
decoded, like corrupt data.
"""

import typing as tp
import zlib

import httpx

MAX_DECODED_STEP = 64 * 1024
MAX_CODINGS = 4
#: The codings decoded here, and the only ones an origin is asked for.
DECODABLE_CODINGS = ("gzip", "deflate")


def _coding_name(value: str) -> str:
    """A content coding as written in a header, normalized: ``x-gzip`` is ``gzip`` (RFC 9110 §8.4.1.3)."""
    name = value.strip().lower()
    return "gzip" if name == "x-gzip" else name


def _codings(content_encoding: tp.Optional[str]) -> tp.List[str]:
    names = (_coding_name(coding) for coding in (content_encoding or "").split(","))
    return [name for name in names if name]


def is_decodable(content_encoding: tp.Optional[str]) -> bool:
    """Whether a body sent with this ``Content-Encoding`` can be decoded here: every coding it lists."""
    return all(name in (*DECODABLE_CODINGS, "identity") for name in _codings(content_encoding))


def _is_accepted(weight: str) -> bool:
    """Whether the weight of an ``Accept-Encoding`` item, ``q=...`` or nothing, leaves its coding acceptable."""
    if not weight:
        return True
    name, _, value = weight.partition("=")
    try:
        return name == "q" and float(value) > 0
    except ValueError:
        return False


def narrow_accept_encoding(values: tp.Sequence[str]) -> str:
    """The ``Accept-Encoding`` to send an origin for a client that sent these field lines (RFC 9110 §12.5.3): what it
    accepts among the codings decoded here, else ``identity``. A client that sent none accepts any."""
    if not values:
        return ", ".join(DECODABLE_CODINGS)
    weights = {}
    for item in ",".join(values).split(","):
        coding, _, weight = item.partition(";")
        weights[_coding_name(coding)] = weight.replace(" ", "").replace("\t", "").lower()
    if "*" in weights:
        for coding in DECODABLE_CODINGS:
            weights.setdefault(coding, weights["*"])
    accepted = [
        f"{coding};{weight}" if weight else coding
        for coding, weight in weights.items()
        if coding in (*DECODABLE_CODINGS, "identity") and _is_accepted(weight)
    ]
    return ", ".join(accepted) or "identity"


class _ZlibStage:
    def __init__(self, wbits: int, step: int, *, raw_fallback: bool = False):
        self._step = step
        self._decompressor = zlib.decompressobj(wbits)
        self._raw_fallback = raw_fallback

    def decode(self, data: bytes) -> tp.Iterator[bytes]:
        try:
            yield from self._drain(data)
        except zlib.error as exc:
            raise httpx.DecodingError(str(exc)) from exc

    def _drain(self, data: bytes) -> tp.Iterator[bytes]:
        if self._raw_fallback:
            # Some servers send raw deflate: tell from the first bytes, like httpx.
            self._raw_fallback = False
            try:
                piece = self._decompressor.decompress(data, self._step)
            except zlib.error:
                self._decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
                piece = self._decompressor.decompress(data, self._step)
        else:
            piece = self._decompressor.decompress(data, self._step)
        while True:
            if piece:
                yield piece
            pending = self._decompressor.unconsumed_tail
            if not pending:
                return
            piece = self._decompressor.decompress(pending, self._step)

    def flush(self) -> tp.Iterator[bytes]:
        try:
            piece = self._decompressor.flush()
        except zlib.error as exc:  # pragma: no cover
            raise httpx.DecodingError(str(exc)) from exc
        if piece:
            yield piece


def _stage(coding: str, step: int) -> tp.Optional[_ZlibStage]:
    if coding == "gzip":
        return _ZlibStage(zlib.MAX_WBITS | 16, step)
    if coding == "deflate":
        return _ZlibStage(zlib.MAX_WBITS, step, raw_fallback=True)
    return None  # identity


class BoundedDecoder:
    """Decodes a body sent with this ``Content-Encoding``, yielding pieces of at most ``step`` bytes.

    ``decode`` takes the body as it arrives, in chunks of any size; ``flush`` is called once at its end. Corrupt data
    raises :class:`httpx.DecodingError`. A body that is not :func:`decodable <is_decodable>` comes out as it went in.
    """

    def __init__(self, content_encoding: tp.Optional[str], *, step: int = MAX_DECODED_STEP):
        codings = _codings(content_encoding)
        self._error: tp.Optional[httpx.DecodingError] = None
        self._stages: tp.List[_ZlibStage] = []
        if not is_decodable(content_encoding):
            return
        if len(codings) > MAX_CODINGS:
            self._error = httpx.DecodingError(f"Too many content codings: {len(codings)} (at most {MAX_CODINGS})")
            return
        # The codings were applied in the order listed: they are undone in reverse.
        stages = (_stage(coding, step) for coding in reversed(codings))
        self._stages = [stage for stage in stages if stage is not None]

    def decode(self, data: bytes) -> tp.Iterator[bytes]:
        if self._error:
            raise self._error
        return self._through(self._stages, data)

    def flush(self) -> tp.Iterator[bytes]:
        if self._error:
            raise self._error
        for index, stage in enumerate(self._stages):
            for piece in stage.flush():
                yield from self._through(self._stages[index + 1 :], piece)

    @classmethod
    def _through(cls, stages: tp.Sequence[_ZlibStage], data: bytes) -> tp.Iterator[bytes]:
        if not stages:
            if data:
                yield data
            return
        for piece in stages[0].decode(data):
            yield from cls._through(stages[1:], piece)
