"""
What the filters sidebar shows: the values a facet offers and their counts. Kept apart from the facets, which only parse
the request.
"""

from datetime import datetime, timedelta

from multidict import MultiDictProxy

from harp_apps.storage.types import IStorage

from .base import AbstractChoicesFacet, AbstractMinMaxFacet, NonExhaustiveFacet


def choices_filter(facet: AbstractChoicesFacet, query: MultiDictProxy, *, meta: dict | None = None):
    names = facet.choices if meta is None else meta.keys()
    payload = {
        "values": [{"name": name, "count": (meta or {}).get(name, {}).get("count", None)} for name in names],
        "current": facet.parse(query),
    }
    if isinstance(facet, NonExhaustiveFacet):
        payload["fallbackName"] = facet.fallback_name
    return payload


def min_max_filter(facet: AbstractMinMaxFacet, query: MultiDictProxy):
    return {
        "values": {"min": None, "max": None},
        "current": facet.parse(query),
    }


class EndpointCounts:
    """Endpoints known to storage with their transaction count, refreshed at most every 25 seconds."""

    def __init__(self, *, storage: IStorage):
        self.storage = storage
        self.meta = {}
        self._refreshed_at = None

    async def refresh(self):
        if not self._refreshed_at or (self._refreshed_at < datetime.now() - timedelta(seconds=25)):
            self._refreshed_at = datetime.now()
            counts = await self.storage.get_facet_meta("endpoint")
            self.meta = {endpoint: {"count": count} for endpoint, count in counts.items()}
