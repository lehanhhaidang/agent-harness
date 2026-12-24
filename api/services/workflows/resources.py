"""Workspace-owned workflow data and files. Storage paths never come from graph inputs."""

import mimetypes
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel

from domain.workflows.marks import Mark
from domain.workflows.resource_nodes import Table, TableSchema
from enums.workflows import Keep
from libs.caller import WorkspaceId
from libs.clock import utcnow
from libs.ids import new_id
from services.files.contracts import FileKey, FileStore, StoredFileMissingError
from services.http_credentials.contracts import HttpAuth, HttpCredentialReader
from services.ingestion.contracts import DocumentReader
from services.quotas.contracts import StorageQuotaReachedError
from services.workflows.run_contracts import NodeFailedError, RunLimits, WorkflowRunId


class FileRef(BaseModel, frozen=True):
    file_id: UUID
    name: str
    mime: str
    size: int
    expires_at: datetime


class TableInfo(TableSchema):
    id: UUID
    schema_version: int


class ClaimInfo(BaseModel):
    id: UUID
    node: str
    state: str
    run_id: UUID


class MarkInfo(BaseModel):
    node: str
    mode: Keep
    value: str | None
    """None until a first run ended."""


class WorkbookCodec(Protocol):
    """Spreadsheet values only, never follow external references or evaluate formulas."""

    def read(self, raw: bytes) -> Iterator[tuple[str, list[Any]]]: ...
    def write(self, rows: list[list[Any]]) -> bytes: ...


class ResourceStore(Protocol):
    """Every lookup and write is scoped to one workspace. Table batches commit atomically.
    Missing files, schema changes, and row conflicts raise NodeFailedError. Claims are unique
    per workflow, node and business key. Test runs cannot reserve production keys."""

    def renew_used_files(self, until: datetime) -> None:
        """Keep uploaded files that a draft or published workflow of their workspace reads until `until`."""
        ...

    def expired_files(self, now: datetime) -> list[tuple[WorkspaceId, UUID]]: ...
    def forget_file(self, ws: WorkspaceId, key: UUID) -> None: ...
    def add_file(self, ws: WorkspaceId, run: WorkflowRunId | None, ref: FileRef) -> None: ...
    def file(self, ws: WorkspaceId, key: UUID) -> FileRef: ...
    def tables(self, ws: WorkspaceId) -> list[TableInfo]: ...
    def create(self, ws: WorkspaceId, schema: TableSchema) -> TableInfo: ...
    def rows(self, ws: WorkspaceId, settings: Table, rows: list[dict[str, Any]]) -> list[dict[str, Any]]: ...
    def claim(self, ws: WorkspaceId, run: WorkflowRunId, node: str, key: str) -> bool: ...
    def claims(self, ws: WorkspaceId, workflow: UUID) -> list[ClaimInfo]: ...
    def release(self, ws: WorkspaceId, workflow: UUID, claim: UUID) -> None: ...
    def newer(self, ws: WorkspaceId, run: WorkflowRunId, node: str, mode: Keep, marks: Sequence[Mark]) -> list[bool]:
        """Which `marks` are above the step's mark from before this run. The highest becomes the mark once the run
        ends, unless it surely did nothing. All pass in a test run, which stores nothing. Raises `mark_busy` when
        another open run is about to raise the mark, and `mark_mode_changed` when it holds another kind of value."""
        ...

    def marks(self, ws: WorkspaceId, workflow: UUID) -> list[MarkInfo]: ...
    def forget_mark(self, ws: WorkspaceId, workflow: UUID, node: str) -> None:
        """Raises `mark_busy` while an open run is about to raise it."""
        ...


@dataclass(frozen=True)
class WebResponse:
    status: int
    headers: dict[str, str]
    data: bytes


type Body = dict[str, Any] | list[Any] | None
"""Sent as JSON."""


class ResourceHttp(Protocol):
    """One guarded request. No redirects or ambient credentials. Refuse oversized results."""

    def request(self, method: str, url: str, headers: dict[str, str], body: Body, auth: HttpAuth | None) -> WebResponse:
        """`auth` is added only if its hosts allow this `url`, over https unless the operator trusts the network;
        otherwise nothing is sent and `credential_host_not_allowed` or `credential_needs_https` is raised. The
        response never repeats the secret."""
        ...


def _key(ws: WorkspaceId, key: UUID) -> FileKey:
    return FileKey(f"files/{ws}/workflows/{key}")


def check_name(name: str) -> None:
    if not name or len(name) > 255 or name in {".", ".."} or any(c in name for c in "/\\:\0\r\n"):
        raise NodeFailedError("invalid_filename")


@dataclass(frozen=True)
class WorkflowResources:
    store: ResourceStore
    files: FileStore
    http: ResourceHttp
    limits: RunLimits
    ceiling: Callable[[], int]
    sheets: WorkbookCodec
    reader: DocumentReader
    credentials: HttpCredentialReader

    def claim(self, ws: WorkspaceId, run: WorkflowRunId, node: str, key: str) -> bool:
        return self.store.claim(ws, run, node, key)

    def newer(self, ws: WorkspaceId, run: WorkflowRunId, node: str, mode: Keep, marks: Sequence[Mark]) -> list[bool]:
        return self.store.newer(ws, run, node, mode, marks)

    def purge_expired(self) -> int:
        """Files a workflow still uses are renewed, never deleted.

        Delete bytes first so a storage failure leaves the record available for retry."""
        now = utcnow()
        self.store.renew_used_files(now + timedelta(days=self.limits.retention_days()))
        expired = self.store.expired_files(now)
        for ws, key in expired:
            self.files.delete(_key(ws, key))
            self.store.forget_file(ws, key)
        return len(expired)

    def save(self, ws: WorkspaceId, run: WorkflowRunId | None, name: str, data: bytes) -> FileRef:
        """Persist bounded bytes under a fresh ID. A failed insert removes its unreferenced bytes."""
        check_name(name)
        if len(data) > self.ceiling():
            raise NodeFailedError("file_too_large")
        ref = FileRef(
            file_id=new_id(),
            name=name,
            mime=mimetypes.guess_type(name)[0] or "application/octet-stream",
            size=len(data),
            expires_at=utcnow() + timedelta(days=self.limits.retention_days()),
        )
        key = _key(ws, ref.file_id)
        self.files.save(key, data)
        recorded = False
        try:
            self.store.add_file(ws, run, ref)
            recorded = True
        except StorageQuotaReachedError as error:
            raise NodeFailedError("storage_quota_reached") from error
        finally:
            if not recorded:
                self.files.delete(key)
        return ref

    def read(self, ws: WorkspaceId, key: UUID) -> tuple[FileRef, bytes]:
        """Recheck ownership and expiry on every read, including after waits."""
        ref = self.store.file(ws, key)
        if ref.expires_at <= utcnow():
            raise NodeFailedError("file_expired")
        if ref.size > self.ceiling():
            raise NodeFailedError("file_too_large")
        try:
            return ref, self.files.load(_key(ws, key))
        except StoredFileMissingError as error:
            raise NodeFailedError("file_missing") from error
