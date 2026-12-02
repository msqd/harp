"""Pydantic registers every parametrized generic model (`Stateful[ProxySettings]`) in its module; docs skip them."""

from typing import Generic, TypeVar

from pydantic import BaseModel

from docs._extensions.autodoc_generics import skip_parametrized_generic

T = TypeVar("T")


class Box(BaseModel, Generic[T]):
    value: T


def skip(name, obj):
    return skip_parametrized_generic(None, "module", name, obj, False, {})


def test_parametrized_generic_is_skipped():
    assert skip("Box[int]", Box[int]) is True


def test_generic_itself_is_left_to_autodoc():
    assert skip("Box", Box) is None


def test_plain_member_is_left_to_autodoc():
    assert skip("value", 3) is None
