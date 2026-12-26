"""Records, ports, and errors of the files slice.

Uploaded files are stored under keys the server generates, scoped by workspace
(`files/{workspace_id}/{uuid}.{ext}`). The name a user uploaded is kept as data only;
it never becomes part of a path.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import NewType, Protocol
from uuid import UUID

from libs.caller import WorkspaceId

FileId = NewType("FileId", UUID)
FileKey = NewType("FileKey", str)

SUPPORTED_EXTENSIONS = frozenset({"txt", "md", "pdf", "docx", "html", "csv", "xlsx"})
"""What the built-in reader can read; a workspace may narrow it, never widen it."""

DEFAULT_MAX_FILE_BYTES = 100 * 1024 * 1024
"""Suggested per-file limit for a workspace that has not set its own (clipped to the system admin's ceiling)."""


# ---------- records ----------


@dataclass(frozen=True, slots=True)
class UploadLimits:
    """Invariant: `max_file_bytes` > 0 and `allowed_extensions` ⊆ `SUPPORTED_EXTENSIONS`, lower case."""

    max_file_bytes: int
    allowed_extensions: frozenset[str]


@dataclass(frozen=True, slots=True)
class Upload:
    filename: str
    """As the user named it; shown back to them, never used as a path."""
    data: bytes


@dataclass(frozen=True, slots=True)
class StoredFile:
    key: FileKey
    workspace_id: WorkspaceId
    filename: str
    extension: str
    size_bytes: int
    """Stored so usage per workspace is a sum."""
    content_hash: str
    """SHA-256 of the bytes, hex."""


# ---------- errors ----------


class FilesError(Exception):
    """Base error of the files slice. `message` is safe to show to the admin."""

    message = "The file could not be processed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class EmptyFileError(FilesError):
    message = "The file is empty."


class FileTooLargeError(FilesError):
    def __init__(self, max_file_bytes: int) -> None:
        super().__init__(f"The file is larger than the limit of {max_file_bytes // (1024 * 1024)} MB.")
        self.max_file_bytes = max_file_bytes


class FileTypeNotAllowedError(FilesError):
    def __init__(self, extension: str, allowed: frozenset[str]) -> None:
        shown = extension or "(none)"
        super().__init__(f"Files of type {shown} are not allowed. Allowed: {', '.join(sorted(allowed))}.")
        self.extension = extension


class FileContentMismatchError(FilesError):
    def __init__(self, extension: str) -> None:
        super().__init__(f"The file content does not match its .{extension} extension.")
        self.extension = extension


class FileUnpacksTooLargeError(FilesError):
    message = "The file unpacks to more data than this server reads. Split it into smaller files."


class StoredFileMissingError(FilesError):
    message = "The stored file no longer exists."


class InvalidUploadLimitsError(FilesError):
    message = "The upload limits are invalid."


# ---------- ports ----------


class FileStore(Protocol):
    """Bytes under server-generated keys. Adapters: local volume now, object storage later.

    Every method refuses a key that would leave the store's root (absolute, `..`), raising
    `ValueError`; keys from `FileService` never do.
    """

    def save(self, key: FileKey, data: bytes) -> None:
        """Write atomically: a reader sees the old content or the new, never a partial file."""
        ...

    def load(self, key: FileKey) -> bytes:
        """Raises `StoredFileMissingError`."""
        ...

    def load_stream(self, key: FileKey) -> Iterator[bytes]:
        """Chunks of the file. Raises `StoredFileMissingError` before yielding."""
        ...

    def exists(self, key: FileKey) -> bool: ...

    def delete(self, key: FileKey) -> None:
        """Succeeds when the file is already gone, so retried deletions are idempotent."""
        ...


class UploadLimitsStore(Protocol):
    def get(self, workspace_id: WorkspaceId) -> UploadLimits | None:
        """The limits the workspace saved, as saved. None: it never saved any."""
        ...

    def save(self, workspace_id: WorkspaceId, limits: UploadLimits) -> None:
        """Insert or replace (one row per workspace)."""
        ...
