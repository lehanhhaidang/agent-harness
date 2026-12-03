"""Storing uploaded files for a workspace.

Invariant: a file stored here passed `check_upload` against its workspace's limits, and its
key starts with `files/{workspace_id}/`, so one workspace's keys never name another's files.
"""

from collections.abc import Callable
from uuid import UUID

from libs.caller import AdminCaller
from services.files.checks import check_upload
from services.files.contracts import FileKey, FileStore, StoredFile, Upload, UploadLimits, UploadLimitsSource


class FileService:
    def __init__(self, store: FileStore, limits: UploadLimitsSource, new_id: Callable[[], UUID]) -> None:
        self.store = store
        self.limits = limits
        self.new_id = new_id

    def limits_for(self, caller: AdminCaller) -> UploadLimits:
        return self.limits.for_workspace(caller.workspace_id)

    def store_upload(self, caller: AdminCaller, upload: Upload) -> StoredFile:
        """Check the upload against the caller's workspace limits and store it under a new key.

        Raises the `FilesError` subtypes of `check_upload`; nothing is written when one is raised.
        The caller records the returned `StoredFile`; until it does, the file is unreferenced.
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
        )
