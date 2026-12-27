"""What the dashboard's pages need to report their own errors to Sentry."""

import re
from typing import NamedTuple
from urllib.parse import urlsplit

from harp.typedefs import GlobalSettings

from .settings import SentrySettings

#: The hosts a content security policy can name: neither an IPv6 address nor an underscore, which browsers ignore there.
_HOST = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*")
#: What Sentry's browser SDK reads as a public key.
_PUBLIC_KEY = re.compile(r"[A-Za-z0-9_]+")
_PATH = re.compile(r"(/[A-Za-z0-9._~-]+)*/[0-9]+")
_DEFAULT_PORTS = {"http": 80, "https": 443}


class BrowserDsn(NamedTuple):
    #: Without its secret part.
    dsn: str
    #: What the browser connects to.
    origin: str


def browser_dsn(config: GlobalSettings) -> BrowserDsn | None:
    """
    The DSN the browser may be given, ``None`` when the application does not run, has no DSN, or has one a browser cannot
    use. Rebuilt from its checked parts: the origin goes to a security header, and the secret part never leaves HARP.
    """
    settings = next((value for value in config.values() if isinstance(value, SentrySettings)), None)
    if settings is None or not settings.enabled or not settings.dsn:
        return None

    parts = urlsplit(settings.dsn.get_secret_value())
    host = parts.hostname or ""
    if not (
        parts.scheme in _DEFAULT_PORTS
        and _HOST.fullmatch(host)
        and _PUBLIC_KEY.fullmatch(parts.username or "")
        and _PATH.fullmatch(parts.path)
    ):
        return None

    port = f":{parts.port}" if parts.port not in (None, _DEFAULT_PORTS[parts.scheme]) else ""
    return BrowserDsn(
        dsn=f"{parts.scheme}://{parts.username}@{host}{port}{parts.path}",
        origin=f"{parts.scheme}://{host}{port}",
    )
