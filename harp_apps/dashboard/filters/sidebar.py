"""
What the filters sidebar shows: the values a facet offers and their counts. Kept apart from the facets, which only parse
the request.
"""

from multidict import MultiDictProxy

from .base import AbstractChoicesFacet, AbstractMinMaxFacet, NonExhaustiveFacet
from .transaction_tag import TransactionTagFacet


def choices_filter(facet: AbstractChoicesFacet, query: MultiDictProxy, *, counts: dict[str, int] | None = None):
    """
    A choices facet as the sidebar shows it. ``counts`` (value to count) comes from storage for the current request; a
    facet with no fixed choices offers the values found in it, and a missing count is 0. Without ``counts``, no count.
    """
    names = counts.keys() if facet.choices is None and counts is not None else facet.choices
    payload = {
        "values": [{"name": name, "count": None if counts is None else counts.get(name, 0)} for name in names],
        "current": facet.parse(query),
    }
    if isinstance(facet, NonExhaustiveFacet):
        payload["fallbackName"] = facet.fallback_name
    return payload


def min_max_filter(facet: AbstractMinMaxFacet, query: MultiDictProxy):
    return {
        "values": ["min", "max"],
        "current": facet.parse(query),
    }


def tag_filter(facet: TransactionTagFacet, query: MultiDictProxy, *, counts: dict[str, dict[str, int]]):
    """
    The tags facet as the sidebar shows it: per tag key, its most frequent values with their counts (highest first, as
    storage ranks them), and the ``{key: [values]}`` currently selected.
    """
    return {
        "values": {
            key: [{"name": name, "count": count} for name, count in values.items()] for key, values in counts.items()
        },
        "current": facet.parse(query),
    }
