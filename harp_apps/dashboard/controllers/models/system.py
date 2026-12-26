from typing import Literal

from pydantic import BaseModel, Field


class SystemPutProxyInput(BaseModel):
    endpoint: str
    action: Literal["up", "down", "checking"]
    index: int = Field(ge=0)
