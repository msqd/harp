from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

#: A JSON number. Both types, so that validation never turns an integer into a float (``0`` into ``0.0``) or back.
Number = int | float


def _without_field_titles(schema: dict):
    """Type generators name a type after its title: maps and lists stay inline, only models have a name."""
    for field in schema.get("properties", {}).values():
        field.pop("title", None)


class _Response(BaseModel):
    """Base of what the dashboard API answers. A key a model does not declare is refused, never silently dropped."""

    model_config = ConfigDict(extra="forbid", from_attributes=True, json_schema_extra=_without_field_titles)

    #: Tells the type generator that this model is not a setting.
    __response_model__: ClassVar[bool] = True


def absent_when_none():
    """A field whose key is left out of the answer, instead of being sent as ``null``."""
    return Field(None, exclude_if=lambda value: value is None)
