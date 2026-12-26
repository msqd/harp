import dataclasses
import datetime
import enum
import json as _json
import math
import traceback
import uuid
from decimal import Decimal

from pydantic import AnyUrl, BaseModel
from whistle import IAsyncEventDispatcher

import harp
from harp.asgi.events import EVENT_CORE_VIEW, ViewEvent
from harp.http import HttpResponse

logger = harp.get_logger(__name__)

STRINGIFIABLES = (
    AnyUrl,
    Decimal,
)

try:
    from freezegun.api import FakeDatetime

    STRINGIFIABLES += (FakeDatetime,)
except ImportError:
    pass


LISTIFIABLES = (set,)


def default(obj):
    # Exact types first (orjson did the same natively): freezegun's FakeDatetime claims every datetime in isinstance.
    if type(obj) is datetime.datetime:
        return (obj if obj.tzinfo else obj.replace(tzinfo=datetime.timezone.utc)).isoformat()
    if type(obj) in (datetime.date, datetime.time):
        return obj.isoformat()
    if isinstance(obj, STRINGIFIABLES):
        return str(obj)
    if isinstance(obj, LISTIFIABLES):
        return list(sorted(obj))
    if isinstance(obj, BaseModel):
        # python mode: the values then follow the rules of this function, as they would in plain data
        return obj.model_dump()
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, enum.Enum):
        return obj.value
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {field.name: getattr(obj, field.name) for field in dataclasses.fields(obj)}
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _key(key):
    if isinstance(key, enum.Enum):
        return _key(key.value)
    if type(key) in (datetime.datetime, datetime.date, datetime.time, uuid.UUID):
        return default(key)
    if isinstance(key, float) and not math.isfinite(key):
        return None
    return key


def _normalize(value):
    """What the stdlib refuses: non-str keys it cannot stringify, and NaN/Infinity (written as null, like orjson)."""
    if isinstance(value, dict):
        return {_key(k): _normalize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _normalizing_default(obj):
    return _normalize(default(obj))


def dumps(value, *, indent=None) -> bytes:
    options = {"separators": None if indent else (",", ":"), "indent": indent, "ensure_ascii": False}
    try:
        text = _json.dumps(value, allow_nan=False, default=default, **options)
    except (TypeError, ValueError):
        # Slow path, only for payloads holding keys or floats the stdlib refuses.
        text = _json.dumps(_normalize(value), allow_nan=False, default=_normalizing_default, **options)
    return text.encode("utf-8")


class json(dict):
    """
    This is a marked dict type that our view event listener will recognize and serialize to json in a response.

    Usage::

        def handler():
            return json({"foo": "bar"})

    """

    pass


def serialize(value):
    return dumps(value)


_SERIALIZATION_ERRORS = (TypeError, ValueError, RecursionError)


def _serialization_failure_response(exc, value) -> HttpResponse:
    logger.exception("Cannot serialize response to json.")
    body = {"error": "Cannot serialize response to json.", "type": type(exc).__name__}
    if harp.DEBUG:
        body.update(message=str(exc), traceback=traceback.format_exc(), value=repr(value))
    return HttpResponse(serialize(body), status=500, content_type="application/json")


def json_response(value) -> HttpResponse:
    """The json response for a value, or a 500 describing why it could not be serialized."""
    try:
        return HttpResponse(serialize(value), content_type="application/json")
    except _SERIALIZATION_ERRORS as exc:
        return _serialization_failure_response(exc, value)


async def on_json_response(event: ViewEvent):
    if isinstance(event.value, (json, BaseModel)):
        event.set_response(json_response(event.value))


def register(dispatcher: IAsyncEventDispatcher):
    dispatcher.add_listener(EVENT_CORE_VIEW, on_json_response)
