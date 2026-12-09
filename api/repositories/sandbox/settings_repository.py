"""SQL implementation of `SandboxSettingsStore`. Every statement filters by `workspace_id`."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import CodeSandboxSetting
from services.sandbox.contracts import SandboxLimits, SandboxSettings


class SqlSandboxSettingsStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, workspace_id: WorkspaceId) -> SandboxSettings | None:
        with self._sessions() as session:
            row = session.scalar(select(CodeSandboxSetting).where(CodeSandboxSetting.workspace_id == workspace_id))
            if row is None:
                return None
            limits = SandboxLimits(row.timeout_seconds, row.memory_mb, row.output_chars)
            return SandboxSettings(row.provider, limits, row.internet_access)

    def save(self, workspace_id: WorkspaceId, settings: SandboxSettings) -> None:
        """The unique workspace decides a race between two first saves; the loser updates instead."""
        try:
            self._write(workspace_id, settings)
        except IntegrityError:
            self._write(workspace_id, settings)

    def _write(self, workspace_id: WorkspaceId, settings: SandboxSettings) -> None:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(CodeSandboxSetting).where(CodeSandboxSetting.workspace_id == workspace_id).with_for_update()
            )
            if row is None:
                row = CodeSandboxSetting(
                    workspace_id=workspace_id,
                    provider=settings.provider,
                    timeout_seconds=settings.limits.timeout_seconds,
                    memory_mb=settings.limits.memory_mb,
                    output_chars=settings.limits.output_chars,
                    internet_access=settings.internet_access,
                )
                session.add(row)
                return
            row.provider = settings.provider
            row.timeout_seconds = settings.limits.timeout_seconds
            row.memory_mb = settings.limits.memory_mb
            row.output_chars = settings.limits.output_chars
            row.internet_access = settings.internet_access
            row.updated_at = utcnow()
