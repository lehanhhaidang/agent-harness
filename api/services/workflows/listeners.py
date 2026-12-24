"""Workflows that listen to a stream of events (spec W11-07). The process that holds the connections is
`event_listener`."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from domain.workflows.events import event_body, event_trigger
from enums.workflows import ListenerStatus
from libs.caller import AdminCaller, WorkspaceId
from libs.sse import ServerEvent
from services.http_credentials.contracts import (
    HttpAuth,
    HttpCredentialId,
    HttpCredentialNotFoundError,
    HttpCredentialReader,
)
from services.workflows.contracts import WorkflowId, WorkflowsError, WorkflowStore
from services.workflows.run_contracts import WorkflowRunId
from services.workflows.runs import WorkflowRunService


@dataclass(frozen=True, slots=True)
class Listener:
    """One stream that a workflow listens to. An equal one needs no new connection."""

    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    version: int
    url: str
    credential_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ListenerState:
    status: ListenerStatus
    since: datetime | None = None
    code: str | None = None
    """Why it is not connected."""
    detail: str | None = None
    skipped: int = 0
    """Events that started nothing since the listener began: not JSON, or above the limits."""


OFF = ListenerState(ListenerStatus.OFF)


class ListenerStates(Protocol):
    """Kept for a minute, so that it is gone soon after nobody listens."""

    def put(self, workflow_id: WorkflowId, state: ListenerState) -> None: ...
    def get(self, workflow_id: WorkflowId) -> ListenerState | None: ...
    def forget(self, workflow_id: WorkflowId) -> None: ...


class StreamFailedError(Exception):
    def __init__(self, code: str, detail: str | None = None, *, lasting: bool = False) -> None:
        super().__init__(detail or code)
        self.code, self.detail = code, detail
        self.lasting = lasting
        """Trying again soon will not help."""


class EventConnection(Protocol):
    @property
    def last_id(self) -> str: ...

    @property
    def retry_seconds(self) -> float | None: ...

    def events(self) -> AsyncIterator[ServerEvent]:
        """Until the server ends the stream. Raises `StreamFailedError`."""
        ...


class EventSource(Protocol):
    def connect(self, url: str, auth: HttpAuth | None, last_id: str) -> AbstractAsyncContextManager[EventConnection]:
        """Raises `StreamFailedError`."""
        ...


@dataclass(frozen=True, slots=True)
class WorkflowListeners:
    workflows: WorkflowStore
    runs: WorkflowRunService
    credentials: HttpCredentialReader
    source: EventSource
    states: ListenerStates
    clock: Callable[[], datetime]

    def wanted(self) -> list[Listener]:
        """The streams of every workflow that is published, on, and listens."""
        found = []
        for target, raw in self.workflows.listening():
            trigger = event_trigger(raw)
            if trigger is not None and target.published_version is not None:
                found.append(
                    Listener(
                        target.workspace_id,
                        target.workflow_id,
                        target.published_version,
                        trigger.url,
                        trigger.credential_id,
                    )
                )
        return found

    def auth(self, listener: Listener) -> HttpAuth | None:
        """Raises `StreamFailedError`."""
        if listener.credential_id is None:
            return None
        try:
            return self.credentials.auth(listener.workspace_id, HttpCredentialId(listener.credential_id))
        except HttpCredentialNotFoundError as error:
            raise StreamFailedError("credential_missing", lasting=True) from error

    def receive(self, listener: Listener, data: str) -> WorkflowRunId | None:
        """Start a run with an event; None when it starts nothing."""
        try:
            return self.runs.start_for_event(
                listener.workspace_id, listener.workflow_id, listener.version, event_body(data)
            )
        except (ValueError, WorkflowsError):
            return None

    def state(self, caller: AdminCaller, workflow_id: WorkflowId) -> ListenerState:
        """Raises `WorkflowNotFoundError`."""
        self.workflows.get(caller.workspace_id, workflow_id)
        return self.states.get(workflow_id) or OFF
