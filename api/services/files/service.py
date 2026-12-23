"""Storing uploaded files for a workspace, and the workspace's upload limits.

Invariants:
- A file stored here passed `check_upload` against its workspace's effective limits, and its
  key starts with `files/{workspace_id}/`, so one workspace's keys never name another's files.
- Effective limits never exceed the operator's ceiling: saved values are refused above it, and
  values saved before the ceiling was lowered are clipped when read.
"""

import hashlib
from collections.abc import Callable, Iterable
from uuid import UUID

from libs.caller import AdminCaller, WorkspaceId
from services.files.checks import check_upload
from services.files.contracts import (
    DEFAULT_MAX_FILE_BYTES,
    SUPPORTED_EXTENSIONS,
    FileKey,
    FileStore,
    InvalidUploadLimitsError,
    StoredFile,
    Upload,
    UploadLimits,
    UploadLimitsStore,
)


class FileService:
    def __init__(
        self, store: FileStore, limits: UploadLimitsStore, read_ceiling: Callable[[], int], new_id: Callable[[], UUID]
    ) -> None:
        """`read_ceiling` gives the system admin's maximum file size in bytes; no workspace may exceed it."""
        self.store = store
        self.limits = limits
        self.read_ceiling = read_ceiling
        self.new_id = new_id

    @property
    def ceiling_bytes(self) -> int:
        return self.read_ceiling()

    @property
    def default_limits(self) -> UploadLimits:
        return UploadLimits(
            max_file_bytes=min(DEFAULT_MAX_FILE_BYTES, self.ceiling_bytes), allowed_extensions=SUPPORTED_EXTENSIONS
        )

    def limits_for(self, caller: AdminCaller) -> UploadLimits:
        return self._effective(caller.workspace_id)

    def set_limits(self, caller: AdminCaller, limits: UploadLimits) -> UploadLimits:
        """Raises `InvalidUploadLimitsError` when the size is not in 1 byte..ceiling or a type is unsupported."""
        extensions = frozenset(e.strip().lower().removeprefix(".") for e in limits.allowed_extensions)
        ceiling = self.ceiling_bytes
        if not 0 < limits.max_file_bytes <= ceiling:
            ceiling_mb = ceiling // (1024 * 1024)
            raise InvalidUploadLimitsError(f"The file size limit must be between 1 byte and {ceiling_mb} MB.")
        if not extensions:
            raise InvalidUploadLimitsError("Allow at least one file type.")
        unsupported = extensions - SUPPORTED_EXTENSIONS
        if unsupported:
            raise InvalidUploadLimitsError(f"Unsupported file types: {', '.join(sorted(unsupported))}.")
        saved = UploadLimits(max_file_bytes=limits.max_file_bytes, allowed_extensions=extensions)
        self.limits.save(caller.workspace_id, saved)
        return saved

    def store_upload(self, caller: AdminCaller, upload: Upload) -> StoredFile:
        """Check the upload against the caller's workspace limits and store it under a new key.

        Raises the `FilesError` subtypes of `check_upload`; nothing is written when one is raised.
        The caller records the returned `StoredFile`; until it does, the file is unreferenced, and
        if recording fails the caller removes it with `delete`.
        """
        extension = check_upload(upload.filename, upload.data, self.limits_for(caller))
        key = FileKey(f"files/{caller.workspace_id}/{self.new_id()}.{extension}")
        self.store.save(key, upload.data)
        return StoredFile(
            key=key,
            workspace_id=caller.workspace_id,
            filename=upload.filename,
            extension=extension,
            size_bytes=len(upload.data),
            content_hash=hashlib.sha256(upload.data).hexdigest(),
        )

    def delete(self, keys: Iterable[FileKey]) -> None:
        """Remove stored bytes. Idempotent; call it after the rows referencing them are gone."""
        for key in keys:
            self.store.delete(key)

    def _effective(self, workspace_id: WorkspaceId) -> UploadLimits:
        saved = self.limits.get(workspace_id)
        if saved is None:
            return self.default_limits
        return UploadLimits(
            max_file_bytes=min(saved.max_file_bytes, self.ceiling_bytes),
            allowed_extensions=saved.allowed_extensions & SUPPORTED_EXTENSIONS,
        )
