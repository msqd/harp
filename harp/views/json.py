import dataclasses
import datetime
import enum
import json as _json
import time
import traceback
import uuid
from decimal import Decimal

from pydantic import AnyUrl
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
    if isinstance(obj, time.struct_time):
        return time.strftime("%Y-%m-%d %H:%M:%S", obj)
    if isinstance(obj, STRINGIFIABLES):
        return str(obj)
    if isinstance(obj, LISTIFIABLES):
        return list(sorted(obj))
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
    return key


def _normalize_keys(value):
    if isinstance(value, dict):
        return {_key(k): _normalize_keys(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_keys(v) for v in value]
    return value


def dumps(value, *, indent=None) -> bytes:
    separators = None if indent else (",", ":")
    try:
        text = _json.dumps(value, separators=separators, indent=indent, ensure_ascii=False, default=default)
    except TypeError:
        # Non-str keys the stdlib refuses (dates, uuids, enums): normalize them, then try again.
        text = _json.dumps(
            _normalize_keys(value), separators=separators, indent=indent, ensure_ascii=False, default=default
        )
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


async def on_json_response(event: ViewEvent):
    if isinstance(event.value, json):
        content_type = "application/json"
        try:
            serialized = serialize(event.value)
            event.set_response(
                HttpResponse(serialized, status=200, content_type=content_type),
            )
        except TypeError as exc:
            logger.exception("Cannot serialize response to json.")
            body = {"error": "Cannot serialize response to json.", "type": type(exc).__name__}
            if harp.DEBUG:
                body.update(message=str(exc), traceback=traceback.format_exc(), value=repr(event.value))
            event.set_response(HttpResponse(serialize(body), status=500, content_type=content_type))


def register(dispatcher: IAsyncEventDispatcher):
    dispatcher.add_listener(EVENT_CORE_VIEW, on_json_response)
