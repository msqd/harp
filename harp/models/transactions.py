import dataclasses
from datetime import datetime
from typing import Annotated, List

from pydantic import Field
from pydantic.json_schema import SkipJsonSchema

from .base import Entity
from .messages import Message
from .redaction import Redaction


REMOTE_MAX_LENGTH = 2048
"""Longest remote base URL a transaction records (the width of its storage column)."""


def encode_markers(markers) -> str | None:
    """Encode transaction markers for the ``markers`` storage column (sorted, comma separated)."""
    return ",".join(sorted(markers)) or None


def decode_markers(value: str | None) -> set:
    """Decode the ``markers`` storage column back to a set."""
    return set(value.split(",")) if value else set()


def encode_cache_flag(cached) -> str | None:
    """Encode a transaction cache-hit flag for the ``x_cached`` storage column.

    A truthy flag is stored as the string ``"true"``; anything else as ``None``.

    The flag comes from the cache itself, through the ``hishel_from_cache`` response extension, not
    from the ``X-Cache`` header. HARP emits that header for clients, but an upstream may emit one of
    its own, so it cannot be read back as evidence of a HARP cache hit.
    """
    return "true" if cached else None


@dataclasses.dataclass(kw_only=True)
class Transaction(Entity):
    """An HTTP transaction, as stored and as sent to the dashboard."""

    id: str = None
    """Unique identifier for this transaction."""

    type: str  # enum http websocket lifecycle ...
    """Type of ASGI transaction: http, websocket, lifecycle, ..."""

    endpoint: str = None
    """Endpoint name, if any (this describes which proxy controller handled the request)."""

    started_at: datetime
    """Timestamp of the transaction start."""

    finished_at: datetime = None
    """Timestamp of the transaction end (if it has ended), or None."""

    # Computed fields

    elapsed: float = None
    """Elapsed time in milliseconds, if the transaction has ended."""

    ttfb: float = None
    """Time to first byte in milliseconds: from the request start to the first response byte sent to the client. Set
    once the transaction has ended, and ``None`` for transactions stored before it was recorded."""

    tpdex: int = None
    """TPDEX score, if the transaction has ended."""

    # Relations

    messages: List[Message] = None
    tags: dict = dataclasses.field(default_factory=dict)

    # Extra attributes
    extras: dict = dataclasses.field(default_factory=dict)

    # Markers, used for transaction management (e.g. skip storage on high pressure)
    markers: set = dataclasses.field(default_factory=set)

    # Which header and query parameter values are replaced by a placeholder before anything is stored
    # (working state: kept out of the serialised form, dict and schema)
    redaction: Annotated[Redaction, Field(exclude=True), SkipJsonSchema] = dataclasses.field(default_factory=Redaction)

    def as_storable_dict(self, /, *, with_messages=False, with_tags=False):
        """Create a dict that can be passed to a storage creation method."""
        data = self._asdict()

        if not with_messages:
            data.pop("messages", None)

        if not with_tags:
            data.pop("tags", None)

        extras = data.pop("extras", {})

        data["markers"] = encode_markers(self.markers)
        data["x_cached"] = encode_cache_flag(extras.get("cached"))
        data["x_method"] = extras.get("method")
        data["x_remote"] = extras.get("remote")
        data["x_no_cache"] = bool(extras.get("no_cache"))
        data["x_status_class"] = extras.get("status_class")

        return data

    def to_dict(self) -> dict:
        """JSON-compatible dict of this transaction. ``ttfb`` is always there: ``null`` where it was not recorded.
        ``markers`` are sorted: a set would list them in an order that changes from a process to the next."""
        return {"ttfb": None, **super().to_dict(), "markers": sorted(self.markers)}

    def _asdict(self, /, *, secure=True):
        result = dataclasses.asdict(self)
        result.pop("redaction", None)
        result["markers"] = sorted(self.markers)
        return result
