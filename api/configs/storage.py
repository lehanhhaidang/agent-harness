"""File storage settings. Operator-level: workspaces cannot change them. Values are suggested defaults."""

from pydantic import Field
from pydantic_settings import BaseSettings


class StorageSettings(BaseSettings):
    STORAGE_FILES_ROOT: str = Field(
        default="storage/files",
        description="Directory for uploaded files; inside the harness-storage volume in Docker.",
    )
    UPLOAD_MAX_FILE_SIZE_MB: int = Field(
        default=100,
        gt=0,
        description="Ceiling on one uploaded file. Workspaces set their own limit up to this value.",
    )
