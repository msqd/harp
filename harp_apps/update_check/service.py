import asyncio
import json
import os
from datetime import UTC, datetime
from typing import Mapping

import httpx
from packaging.version import InvalidVersion, Version
from prometheus_client import Gauge

from harp import __version__, get_logger

from .settings import UpdateCheckSettings

#: Under the ``harp`` logger, whose level (info) shows the notice by default: ``harp_apps`` loggers only show warnings.
LOGGER_NAME = "harp.update_check"
logger = get_logger(LOGGER_NAME)

#: Opt-out environment variable: when true, no request is ever made.
ENV_DISABLE = "HARP_NO_UPDATE_CHECK"

#: Set to ``docker`` by the official image, to give the matching install hint.
ENV_DISTRIBUTION = "HARP_DISTRIBUTION"

USER_AGENT = "harp-update-check"
TIMEOUT = 3.0
#: Bounds the whole fetch: httpx's timeout applies to each step, so a slow trickle would never end.
OVERALL_TIMEOUT = 3.0
MAX_BODY_SIZE = 1024 * 1024

RELEASE_NOTES_URL = "https://docs.harp-project.net/en/stable/changelogs/index.html"
DOCKER_IMAGE = "makersquad/harp-proxy"

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})

UPDATE_AVAILABLE = Gauge(
    "harp_update_available",
    "A newer stable release exists (1), by kind: the highest patch of the running line, or the latest overall.",
    ["kind", "version"],
)


class InvalidReleases(ValueError):
    pass


def _parse_running_version(current: str) -> Version | None:
    """The running version, when it is a stable release. Dev, local and pre-release builds are not."""
    try:
        version = Version(current)
    except InvalidVersion:
        return None
    if version.is_prerelease or version.is_devrelease or version.local:
        return None
    return version


def _stable_versions(document) -> list[Version]:
    """Stable, non-yanked versions of a PyPI JSON document. Malformed version strings are ignored."""
    releases = document.get("releases") if isinstance(document, dict) else None
    if not isinstance(releases, dict):
        raise InvalidReleases("no releases")

    versions = []
    for name, files in releases.items():
        if not isinstance(files, list) or not files:
            continue
        if all(isinstance(f, dict) and f.get("yanked") for f in files):
            continue
        try:
            version = Version(name)
        except InvalidVersion:
            continue
        if version.is_prerelease or version.is_devrelease or version.local:
            continue
        versions.append(version)
    return versions


async def _fetch(client: httpx.AsyncClient, url: str):
    """The JSON document at url, reading no more than MAX_BODY_SIZE raw bytes, never decompressed."""
    body = bytearray()
    async with client.stream("GET", url) as response:
        response.raise_for_status()
        if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
            raise InvalidReleases("unexpected content encoding")
        async for chunk in response.aiter_raw():
            body += chunk
            if len(body) > MAX_BODY_SIZE:
                raise InvalidReleases("body too large")
    return json.loads(body)


class UpdateCheck:
    """Looks for newer stable releases, and remembers what it found."""

    def __init__(
        self,
        settings: UpdateCheckSettings,
        *,
        current: str | None = None,
        environ: Mapping[str, str] = os.environ,
    ):
        self.settings = settings
        self.current = current if current is not None else __version__
        self.environ = environ

        self._running = _parse_running_version(self.current)
        self.latest_patch: str | None = None
        self.latest: str | None = None
        self.checked_at: datetime | None = None
        self._announced: set[str] = set()

    @property
    def enabled(self) -> bool:
        return (
            self.settings.enabled
            and self._running is not None
            and self.environ.get(ENV_DISABLE, "").strip().lower() not in _TRUE_VALUES
        )

    async def run(self):
        """Check now, then every interval, until cancelled."""
        if not self.enabled:
            return
        while True:
            await self.check()
            await asyncio.sleep(self.settings.interval_seconds)

    async def check(self):
        """One check. Any failure is logged at debug level and leaves the last result untouched."""
        if not self.enabled:
            return
        try:
            # We ask for identity and read raw bytes: a server answering compressed anyway fails the check, so the
            # size cap always counts bytes as sent and nothing is ever decompressed.
            headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
            async with asyncio.timeout(OVERALL_TIMEOUT):
                async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=True, headers=headers) as client:
                    versions = _stable_versions(await _fetch(client, self.settings.url))
        except Exception as exc:
            # Cap the text, then escape it (%r): no control characters reach the log. Never repr(exc): some repr the body.
            logger.debug("Update check failed, ignored: %s: %r", type(exc).__name__, str(exc)[:200])
            return
        self._record(versions)

    def _record(self, versions: list[Version]):
        running = self._running
        newer = [v for v in versions if v > running]
        patch = max((v for v in newer if (v.major, v.minor) == (running.major, running.minor)), default=None)
        latest = max(newer, default=None)

        self.latest_patch = str(patch) if patch else None
        self.latest = str(latest) if latest else None
        self.checked_at = datetime.now(UTC)

        UPDATE_AVAILABLE.clear()
        for kind, version in (("patch", self.latest_patch), ("latest", self.latest)):
            if version:
                UPDATE_AVAILABLE.labels(kind=kind, version=version).set(1)
        for version in dict.fromkeys((self.latest_patch, self.latest)):
            if version and version not in self._announced:
                self._announced.add(version)
                self._announce(version)

    def _announce(self, version: str):
        if self.environ.get(ENV_DISTRIBUTION) == "docker":
            hint = f"docker pull {DOCKER_IMAGE}:{version}"
        else:
            hint = f"pip install -U harp-proxy=={version}" if version != self.latest else "pip install -U harp-proxy"
        logger.info(
            "HARP %s is available (running %s). Release notes: %s. To update: %s",
            version,
            self.current,
            RELEASE_NOTES_URL,
            hint,
        )

    @staticmethod
    def disabled_dict() -> dict:
        """What is reported when the application is not loaded."""
        return {"enabled": False, "current": __version__, "latest": None, "latest_patch": None, "checked_at": None}

    def as_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "current": self.current,
            "latest": self.latest,
            "latest_patch": self.latest_patch,
            "checked_at": self.checked_at.isoformat() if self.checked_at else None,
        }
