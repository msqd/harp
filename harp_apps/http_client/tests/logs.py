"""Capture what the http client logs, rendered as in production."""

import io
import logging
from contextlib import contextmanager

import structlog

from harp._logging import LOGGING_FORMATTERS


@contextmanager
def debug_log(log_format: str):
    """What the ``harp_apps.http_client`` loggers write at debug level, rendered by HARP's own ``log_format``."""
    options = {key: value for key, value in LOGGING_FORMATTERS[log_format].items() if key != "()"}
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(structlog.stdlib.ProcessorFormatter(**options))
    logger = logging.getLogger("harp_apps.http_client")
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield output
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
