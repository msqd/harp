from multidict import MultiDictProxy

from harp_apps.storage.constants import TAG_NAME_MAX_LENGTH, TAG_VALUE_MAX_LENGTH

from .base import MAX_FACET_VALUES, AbstractFacet, TooManyFacetValues


class TransactionTagFacet(AbstractFacet):
    """
    Filter on tags, ``tag=key:value`` repeated, split on the first ``:``. Values of one key match any, different keys
    must all match. ``parse`` gives ``{key: [values]}`` or ``None``; a NUL byte is decided by storage. A pair too long to
    be stored is kept: it matches nothing, as it should.
    """

    name = "tag"

    def parse(self, query: MultiDictProxy):
        requested = list(dict.fromkeys(value for value in query.getall(self.name, []) if value))
        if len(requested) > MAX_FACET_VALUES:
            raise TooManyFacetValues(f"Too many values for the {self.name} filter (at most {MAX_FACET_VALUES})")

        tags: dict[str, list[str]] = {}
        for pair in requested:
            key, separator, value = pair.partition(":")
            if not separator or not key:
                raise ValueError(f"Invalid {self.name!r} filter: expected key:value, got {_shorten(pair)!r}")
            tags.setdefault(key, []).append(value)
        return tags or None


def _shorten(value: str, limit: int = TAG_NAME_MAX_LENGTH + TAG_VALUE_MAX_LENGTH + 1) -> str:
    return value if len(value) <= limit else value[:limit] + "..."
