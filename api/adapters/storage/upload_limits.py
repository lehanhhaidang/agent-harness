"""`UploadLimitsSource` until workspaces store their own limits (P1 step 2).

Every workspace gets the suggested defaults, clipped to the operator's ceiling. When
workspace values are stored, a repository-backed source replaces this one and clips the
same way.
"""

from libs.caller import WorkspaceId
from services.files.contracts import DEFAULT_MAX_FILE_BYTES, SUPPORTED_EXTENSIONS, UploadLimits


class DefaultUploadLimits:
    def __init__(self, ceiling_bytes: int) -> None:
        """`ceiling_bytes` is the operator's maximum; no workspace may exceed it."""
        self._limits = UploadLimits(
            max_file_bytes=min(DEFAULT_MAX_FILE_BYTES, ceiling_bytes),
            allowed_extensions=SUPPORTED_EXTENSIONS,
        )

    def for_workspace(self, workspace_id: WorkspaceId) -> UploadLimits:
        del workspace_id
        return self._limits
