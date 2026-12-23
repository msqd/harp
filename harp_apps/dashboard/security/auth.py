import secrets
from typing import Optional

from harp import get_logger
from harp_apps.dashboard.passwords import hash_password
from harp_apps.dashboard.settings.auth import BasicAuthSettings, NoAuthSettings, User

logger = get_logger(__name__)

GENERATED_USERNAME = "admin"


def resolve_authentication(
    auth: Optional[BasicAuthSettings | NoAuthSettings], bind: str
) -> Optional[BasicAuthSettings]:
    """
    Returns the basic authentication enforced by the dashboard, or None if it was explicitly left open.

    Without configured authentication, a random password is generated and logged once. It is only kept as a hash.
    The warning names the address the dashboard listens on (``bind``).
    """
    if isinstance(auth, NoAuthSettings):
        return None

    if auth is not None:
        return auth

    password = secrets.token_urlsafe(24)
    # The one place the generated credentials are announced: they stay in the message, never in a field.
    logger.warning(
        "Dashboard login on %s (generated for this boot only): username=%s password=%s — set dashboard.auth to choose your own.",
        bind,
        GENERATED_USERNAME,
        password,
    )
    return BasicAuthSettings(
        type="basic",
        algorithm="pbkdf2_sha256",
        users={GENERATED_USERNAME: User(password=hash_password("pbkdf2_sha256", password))},
    )
