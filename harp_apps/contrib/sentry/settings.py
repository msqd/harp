import importlib.util
from typing import Optional

from pydantic import Field, model_validator

from harp.config import ApplicationSettingsMixin, Configurable, Secret


class SentrySettings(ApplicationSettingsMixin, Configurable):
    dsn: Optional[Secret] = None
    traces_sample_rate: Optional[float] = Field(
        default=None,
        ge=0,
        le=1,
        description="Share of requests traced, from 0 to 1. Unset, nothing is traced, "
        "not even a request whose caller already sampled it.",
    )

    @model_validator(mode="after")
    def _check_dsn_is_usable(self):
        if not self.dsn:
            return self
        if importlib.util.find_spec("sentry_sdk") is None:
            raise ValueError(
                "sentry.dsn needs the sentry-sdk package, which is not installed: pip install harp-proxy[sentry]"
            )

        from sentry_sdk.utils import Dsn

        try:
            Dsn(self.dsn.get_secret_value())
        except ValueError:
            # The SDK's message quotes parts of the DSN, the key among them.
            raise ValueError("sentry.dsn is not a valid DSN, expected https://<key>@<host>/<project>") from None
        return self
