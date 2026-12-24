"""What people asked an agent and what it answered, for the admins of its workspace (spec AC-03).

`ChatService` stays bound to one end user; everything here is read-only and scoped by workspace and app.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

from enums.chat import MessageStatus
from enums.deployments import DeploymentKind
from libs.caller import AdminCaller, AppId, DeploymentId, WorkspaceId
from services.chat.contracts import AnsweredQuestion, ConversationId, MessageSource, RunId, ToolCallRecord
from services.chat.events import Usage

MAX_PAGE = 100
SEARCH_LENGTH = 200


@dataclass(frozen=True, slots=True)
class ConversationFilter:
    """Every set field must match."""

    deployment_id: DeploymentId | None = None
    since: datetime | None = None
    """Compared with the last activity, inclusive; `until` is exclusive."""
    until: datetime | None = None
    search: str = ""
    """Text in the title, the end user's id, a question, or an answer; empty matches everything."""
    failed: bool = False
    """Only conversations with at least one failed answer."""
    before: ConversationId | None = None
    """The last conversation of the page before."""


@dataclass(frozen=True, slots=True)
class ConversationRow:
    id: ConversationId
    title: str | None
    created_at: datetime
    updated_at: datetime
    deployment_id: DeploymentId
    deployment_name: str
    deployment_kind: DeploymentKind
    user_subject: str
    user_name: str | None
    """The verified `name` claim of the newest message, when the host sends one."""
    is_anonymous: bool
    message_count: int
    failed_count: int


@dataclass(frozen=True, slots=True)
class LoggedMessage:
    run_id: RunId
    query: str
    answer: str
    status: MessageStatus
    error_code: str | None
    created_at: datetime
    sources: tuple[MessageSource, ...]
    tool_calls: tuple[ToolCallRecord, ...]
    attachments: tuple[str, ...]
    """File names, in the order they were attached."""
    model_provider: str | None
    model_name: str | None
    prompt_version: int | None
    usage: Usage
    latency_ms: int | None
    questions: tuple[AnsweredQuestion, ...] = ()


@dataclass(frozen=True, slots=True)
class ConversationLog:
    conversation: ConversationRow
    messages: tuple[LoggedMessage, ...]
    """Oldest first."""


class ConversationLogStore(Protocol):
    """Leaves out the deployments the platform makes for itself, and agents it manages.

    Both methods raise `AppNotFoundError` when the workspace has no such agent.
    """

    def search(
        self, workspace_id: WorkspaceId, app_id: AppId, wanted: ConversationFilter, limit: int
    ) -> tuple[ConversationRow, ...]:
        """Last active first."""
        ...

    def read(self, workspace_id: WorkspaceId, app_id: AppId, conversation_id: ConversationId) -> ConversationLog:
        """Without the answered questions. Raises `ConversationNotFoundError`."""
        ...


class AnsweredQuestions(Protocol):
    def answered_questions(self, run_ids: Sequence[RunId]) -> Mapping[RunId, tuple[AnsweredQuestion, ...]]: ...


@dataclass(frozen=True, slots=True)
class ConversationLogService:
    """What the app hides from end users (history, sources, tool activity) is not hidden here."""

    store: ConversationLogStore
    questions: AnsweredQuestions

    def search(
        self, caller: AdminCaller, app_id: AppId, wanted: ConversationFilter, limit: int
    ) -> tuple[ConversationRow, ...]:
        cleaned = replace(wanted, search=wanted.search.strip())
        return self.store.search(caller.workspace_id, app_id, cleaned, max(1, min(limit, MAX_PAGE)))

    def read(self, caller: AdminCaller, app_id: AppId, conversation_id: ConversationId) -> ConversationLog:
        """Raises `AppNotFoundError` or `ConversationNotFoundError`."""
        log = self.store.read(caller.workspace_id, app_id, conversation_id)
        asked = self.questions.answered_questions([message.run_id for message in log.messages])
        messages = tuple(replace(message, questions=asked.get(message.run_id, ())) for message in log.messages)
        return replace(log, messages=messages)
