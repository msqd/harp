from functools import cache
from typing import Any, Generic, TypeVar

from pydantic import TypeAdapter


@cache
def _adapter(cls: type) -> TypeAdapter:
    return TypeAdapter(cls)


def _without_titles(node):
    """Drop the titles pydantic derives from names: type generators name things from keys."""
    if isinstance(node, dict):
        return {k: _without_titles(v) for k, v in node.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(node, list):
        return [_without_titles(v) for v in node]
    return node


class Entity:
    """Base for domain entities (dataclasses), serialised and described through pydantic."""

    id: Any

    def to_dict(self) -> dict:
        """JSON-compatible dict of this entity, unset (None) fields omitted."""
        return _adapter(type(self)).dump_python(self, mode="json", exclude_none=True)

    @classmethod
    def json_schema(cls) -> dict:
        """JSON schema of this entity, as it is serialised by :meth:`to_dict`."""
        return _without_titles(_adapter(cls).json_schema(mode="serialization"))

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        schema = handler(core_schema)
        if cls.__doc__:
            handler.resolve_ref_schema(schema)["description"] = cls.__doc__
        return schema


TResult = TypeVar("TResult")


class Results(Generic[TResult]):
    def __init__(self):
        self.items: list[TResult] = []
        self.meta = {}

    def __len__(self):
        return len(self.items)

    def __getitem__(self, item):
        return self.items[item]

    def append(self, item: TResult):
        self.items.append(item)
