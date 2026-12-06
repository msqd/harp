import logging.config
import os
import structlog
from typing import Any, Optional

shared_processors = [
    structlog.stdlib.add_logger_name,
    structlog.stdlib.add_log_level,
    structlog.stdlib.ExtraAdder(),
    structlog.processors.TimeStamper(fmt="iso"),
]

processors = [
    structlog.stdlib.filter_by_level,
    structlog.contextvars.merge_contextvars,
    *shared_processors,
    structlog.dev.set_exc_info,
    structlog.stdlib.PositionalArgumentsFormatter(),
    structlog.processors.StackInfoRenderer(),
    structlog.processors.UnicodeDecoder(),
    structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
]

LOGGING_FORMATTERS = {
    "json": {
        "()": structlog.stdlib.ProcessorFormatter,
        "processors": [
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.ExceptionRenderer(structlog.tracebacks.ExceptionDictTransformer(show_locals=False)),
            structlog.processors.JSONRenderer(),
        ],
        "foreign_pre_chain": shared_processors,
    },
    "plain": {
        "()": structlog.stdlib.ProcessorFormatter,
        "processor": structlog.dev.ConsoleRenderer(
            exception_formatter=structlog.dev.plain_traceback,
            colors=False,
        ),
        "foreign_pre_chain": shared_processors,
    },
    "pretty": {
        "()": structlog.stdlib.ProcessorFormatter,
        "processor": structlog.dev.ConsoleRenderer(
            exception_formatter=structlog.dev.plain_traceback,
        ),
        "foreign_pre_chain": shared_processors,
    },
    "keyvalue": {
        "()": structlog.stdlib.ProcessorFormatter,
        "processors": [
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            structlog.processors.KeyValueRenderer(key_order=["timestamp", "level", "event", "logger"]),
        ],
        "foreign_pre_chain": shared_processors,
    },
}

DEFAULT_LOGGING_FORMAT = "pretty"


class InvalidLoggingFormat(ValueError):
    """``LOGGING_FORMAT`` names a format that does not exist."""


def _get_logging_format() -> str:
    name = os.environ.get("LOGGING_FORMAT") or DEFAULT_LOGGING_FORMAT
    if name not in LOGGING_FORMATTERS:
        raise InvalidLoggingFormat(
            f"Invalid LOGGING_FORMAT {name!r}, accepted values: {', '.join(sorted(LOGGING_FORMATTERS))}."
        )
    return name


def _get_logging_level(name: Optional[str], *, default="warning"):
    varname = "_".join(filter(None, ("LOGGING", name.upper() if name is not None else None)))
    return os.environ.get(varname, default).upper()


def build_logging_config() -> dict[str, Any]:
    """Stdlib logging configuration for the current environment (``LOGGING_*`` variables)."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": LOGGING_FORMATTERS,
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": _get_logging_format(),
            },
        },
        "root": {
            "handlers": ["console"],
            "level": _get_logging_level(None, default="info"),
        },
        "loggers": {
            "harp": {"level": _get_logging_level("harp", default="info")},
            "harp.event_dispatcher": {"level": _get_logging_level("events")},
            "harp_apps": {"level": _get_logging_level("harp")},
            "harp_apps.http_cache": {"level": _get_logging_level("http_cache")},
            "harp_apps.http_client": {"level": _get_logging_level("http_client")},
            "harp_apps.proxy": {"level": _get_logging_level("proxy")},
            "harp_apps.storage": {"level": _get_logging_level("storage")},
            "httpcore": {"level": _get_logging_level("http_core")},
            "httpx": {"level": _get_logging_level("http_core")},
            "hypercorn.access": {"level": _get_logging_level("http", default="info")},
            "hypercorn.error": {"level": _get_logging_level("http", default="info")},
            "sqlalchemy.engine": {"level": _get_logging_level("sql")},
        },
    }


def configure_logging() -> None:
    """Apply stdlib and structlog configuration. Called by the command line entrypoint, never at import."""
    logging.config.dictConfig(build_logging_config())

    structlog.configure(
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        processors=processors,
        cache_logger_on_first_use=True,
    )


def get_logger(name, *args: Any, **initial_values: Any) -> Any:
    if name == "env_py":
        name = "__migrations__"
    else:
        try:
            pkg, mod = name.rsplit(".", 1)
        except ValueError:
            return structlog.get_logger(name, *args, **initial_values)
        if mod in ("__init__", "__main__", "__app__"):
            name = pkg

    return structlog.get_logger(name, *args, **initial_values)


__all__ = ["InvalidLoggingFormat", "configure_logging", "get_logger"]
