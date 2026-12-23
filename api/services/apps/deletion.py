"""Deleting an app for good (spec W-delete-agent)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Protocol
from uuid import UUID

from enums.apps import AppUseKind
from libs.caller import AccountId, AdminCaller, AppId, WorkspaceId
from services.apps.contracts import AppsError
from services.chat.contracts import ConversationId, RunEventStream, RunId, StopFlags
from services.chat.events import Stopped
from services.deployments.contracts import DeploymentRecord
from services.files.contracts import FileKey

logger = logging.getLogger(__name__)

# ---------- records ----------


@dataclass(frozen=True, slots=True)
class AppUse:
    kind: AppUseKind
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class AppDeletionPreview:
    used_by: tuple[AppUse, ...]
    """Empty when the app can be deleted now."""
    channels: tuple[DeploymentRecord, ...]
    """The deployments admins see; they stop working."""
    conversation_count: int


@dataclass(frozen=True, slots=True)
class UnfinishedRun:
    id: RunId
    conversation_id: ConversationId
    waiting: bool
    """Paused for an approval or an answer, so no worker will end it."""


@dataclass(frozen=True, slots=True)
class RemovedApp:
    """What is left to clean up outside the database once the app's rows are gone."""

    runs: tuple[UnfinishedRun, ...]
    file_keys: tuple[FileKey, ...]


# ---------- errors ----------


class AppInUseError(AppsError):
    """Invariant: `used_by` is not empty."""

    def __init__(self, used_by: tuple[AppUse, ...]) -> None:
        names = ", ".join(use.name for use in used_by)
        super().__init__(f"This agent is in use by {names}. Stop using it there first.")
        self.used_by = used_by


# ---------- ports ----------


class AppDeletionStore(Protocol):
    """Scoped by `workspace_id`. Both raise `AppNotFoundError`, also for an app the harness made."""

    def inspect(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[tuple[AppUse, ...], int]:
        """What uses the app, and how many conversations it has."""
        ...

    def delete(self, workspace_id: WorkspaceId, app_id: AppId, by: AccountId) -> RemovedApp:
        """Delete the app and everything it owns, and record who did it, in one transaction.

        Raises `AppInUseError`; nothing changes then.
        """
        ...


class AppDeployments(Protocol):
    def list_by_app(self, workspace_id: WorkspaceId, app_id: AppId) -> list[DeploymentRecord]:
        """Without the hidden ones. Raises `AppNotFoundError`."""
        ...


class ChannelDisconnect(Protocol):
    def disconnect(self, workspace_id: WorkspaceId, deployment: DeploymentRecord) -> None: ...


class StoredFiles(Protocol):
    def delete(self, keys: tuple[FileKey, ...]) -> None: ...


# ---------- use case ----------


@dataclass(frozen=True, slots=True)
class AppDeletionService:
    """Every admin (owner or admin) may delete an app nothing else uses.

    The rows go in one transaction. What lives outside the database is cleaned up after it, each part on its own:
    a failure there is logged and never brings the app back.
    """

    store: AppDeletionStore
    deployments: AppDeployments
    channels: ChannelDisconnect
    files: StoredFiles
    stop_flags: StopFlags
    events: RunEventStream
    run_ended: Callable[[UUID], None]
    """Wakes a workflow run that waits for an answer of the app."""
    clock: Callable[[], datetime]

    def preview(self, caller: AdminCaller, app_id: AppId) -> AppDeletionPreview:
        used_by, conversations = self.store.inspect(caller.workspace_id, app_id)
        channels = tuple(self.deployments.list_by_app(caller.workspace_id, app_id))
        return AppDeletionPreview(used_by, channels, conversations)

    def delete(self, caller: AdminCaller, app_id: AppId) -> None:
        """Raises `AppNotFoundError` or `AppInUseError`."""
        channels = self.deployments.list_by_app(caller.workspace_id, app_id)
        removed = self.store.delete(caller.workspace_id, app_id, caller.account_id)
        for run in removed.runs:
            _attempt(app_id, "stopping a run", partial(self._end, run))
        for channel in channels:
            _attempt(app_id, "disconnecting a channel", partial(self.channels.disconnect, caller.workspace_id, channel))
        _attempt(app_id, "removing files", partial(self.files.delete, removed.file_keys))

    def _end(self, run: UnfinishedRun) -> None:
        """A running run stops at its worker's next check; a waiting one, which has no worker, ends here."""
        self.stop_flags.request_stop(run.id)
        if run.waiting:
            stopped = Stopped(run_id=run.id, conversation_id=run.conversation_id, created_at=self.clock())
            self.events.publish(run.id, stopped)
            self.run_ended(run.id)


def _attempt(app_id: AppId, step: str, action: Callable[[], None]) -> None:
    try:
        action()
    except Exception:
        logger.exception("app %s was deleted, but %s failed", app_id, step)
