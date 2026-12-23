"""Deleting rows of stored files, shared by the slices that own files."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from libs.caller import WorkspaceId
from models import UploadedFile
from services.files.contracts import FileKey


def delete_file_rows(session: Session, workspace_id: WorkspaceId, file_ids: Sequence[UUID]) -> tuple[FileKey, ...]:
    """Delete file rows nothing references any more, and return their storage keys: the caller removes the bytes
    after the commit."""
    if not file_ids:
        return ()
    mine = (UploadedFile.workspace_id == workspace_id, UploadedFile.id.in_(file_ids))
    keys = tuple(FileKey(key) for key in session.scalars(select(UploadedFile.storage_key).where(*mine)))
    session.execute(delete(UploadedFile).where(*mine))
    return keys
