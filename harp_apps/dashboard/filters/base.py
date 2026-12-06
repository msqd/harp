from multidict import MultiDictProxy

from harp_apps.storage.utils.sql import without_nul
from harp_apps.dashboard.filters.utils import flatten_facet_value, str_to_float_or_none


MAX_FACET_VALUES = 100
"""Most values a choices facet accepts in one request: beyond, storage engines refuse the query."""


class TooManyFacetValues(ValueError):
    """The request asks a facet for more values than :data:`MAX_FACET_VALUES`."""


class AbstractFacet:
    """
    A way to filter the transaction list. A facet only reads the request: ``parse(query)`` gives what storage filters
    on, and holds no state. What the sidebar shows (choices, counts) lives in :mod:`.sidebar`.
    """

    name = "name"

    def parse(self, query: MultiDictProxy):
        raise NotImplementedError


class AbstractChoicesFacet(AbstractFacet):
    choices: list | None = []
    """Values accepted by the filter. ``None`` accepts whatever the request asks for."""

    exhaustive = True

    def _requested(self, query: MultiDictProxy):
        """Requested values, comma split, without NUL bytes (PostgreSQL refuses them in text)."""
        return [without_nul(value) for value in flatten_facet_value(query.getall(self.name, []))]

    def parse(self, query: MultiDictProxy):
        requested = list(dict.fromkeys(value for value in self._requested(query) if value))
        if len(requested) > MAX_FACET_VALUES:
            raise TooManyFacetValues(f"Too many values for the {self.name} filter (at most {MAX_FACET_VALUES})")
        if self.choices is not None:
            requested = [value for value in requested if value in self.choices]
        return requested or None


class AbstractMinMaxFacet(AbstractFacet):
    def parse(self, query: MultiDictProxy):
        return {
            "min": str_to_float_or_none(query.get(self.name + "min", "")),
            "max": str_to_float_or_none(query.get(self.name + "max", "")),
        }


class NonExhaustiveFacet(AbstractChoicesFacet):
    exhaustive = False
    fallback_name = "NULL"

    def __init__(self):
        self.choices = [*self.choices, "NULL"]
