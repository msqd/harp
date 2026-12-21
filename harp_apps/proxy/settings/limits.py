from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, ByteSize, Field

UNLIMITED = "unlimited"


def _spell_unlimited(value: Any) -> Any:
    """``unlimited`` in any case, surrounding spaces ignored. Every other value is left to the size parser."""
    if isinstance(value, str) and value.strip().lower() == UNLIMITED:
        return UNLIMITED
    return value


#: A positive size (a byte count or a size with its unit), or ``unlimited``. One spelling for YAML, ``--set`` and the
#: environment, where YAML's ``null`` does not exist.
ByteSizeOrUnlimited = Annotated[
    Annotated[ByteSize, Field(gt=0)] | Literal["unlimited"],
    BeforeValidator(_spell_unlimited),
]
