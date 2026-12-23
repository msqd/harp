from typing import Annotated

from pydantic import Field

from harp.config import Configurable

Rate = Annotated[float, Field(ge=0, le=1)]


class SamplingSettings(Configurable):
    """Share of the transactions that are stored, uniformly at random. The other ones are proxied but leave no trace."""

    rate: Rate = 1
    """Global rate, from 0 (store nothing) to 1 (store everything)."""

    endpoints: dict[str, Rate] = {}
    """Rate per endpoint name, overriding the global rate."""

    def rate_for(self, endpoint: str | None) -> float:
        return self.endpoints.get(endpoint, self.rate)
