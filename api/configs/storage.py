"""File storage and embedding cache settings.

Operator-level: workspaces cannot change them. Values are suggested defaults.
"""

from pydantic import Field
from pydantic_settings import BaseSettings


class StorageSettings(BaseSettings):
    STORAGE_FILES_ROOT: str = Field(
        default="storage/files",
        description="Directory for uploaded files; inside the dawkeep_storage volume in Docker.",
    )
    EMBEDDING_QUERY_CACHE_SECONDS: int = Field(
        default=600,
        gt=0,
        description="How long a query's embedding stays cached; each hit restarts the period.",
    )
