from typing import Optional

from harp.config import ApplicationSettingsMixin

from .blobs import BlobStorageSettings
from .database import DatabaseSettings
from .redis import RedisSettings
from .sampling import SamplingSettings


class StorageSettings(ApplicationSettingsMixin, DatabaseSettings):
    migrate: bool = True
    blobs: BlobStorageSettings = BlobStorageSettings()
    redis: Optional[RedisSettings] = None
    sampling: SamplingSettings = SamplingSettings()
