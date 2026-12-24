"""What workflow steps call outside the run: models, tools, knowledge (spec P4-05, items 6-8), and channel
connections (spec P4-08, part B).

They reuse the chat's model runner, the tool registry, and retrieval, so a step behaves as the same call in a chat.
"""

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from itertools import starmap
from typing import Any
from uuid import UUID

from domain.tools.arguments import ArgumentTypeError, typed_arguments
from domain.tools.calls import arguments_hash
from enums.audit import AuditAction, AuditActor
from enums.knowledge import FusionMode, RetrievalMethod
from enums.tools import ToolSource
from libs.caller import AppId, WorkspaceId
from services.audit.contracts import AuditLog, NewAuditEvent
from services.channels.composing import ComposeError, Extras
from services.channels.contracts import (
    ChannelSendError,
    ConnectionId,
    ConnectionNotFoundError,
    LinkButton,
    OutgoingFile,
    OutgoingMessage,
)
from services.channels.service import ConnectionService
from services.chat.contracts import (
    ChatModelError,
    ChatModelRunner,
    ChatNotConfiguredError,
    ModelCredentials,
    ModelRequest,
    TextChunk,
    ToolCall,
)
from services.knowledge.contracts import KnowledgeBaseId, KnowledgeBaseNotFoundError, RetrievalSettings
from services.retrieval.contracts import MultiRetrievalRequest, Requester
from services.retrieval.service import RetrievalService
from services.tools.contracts import ToolContext, ToolsError
from services.tools.service import ToolService
from services.workflows.run_contracts import (
    KnowledgeSearch,
    ModelAnswer,
    NodeFailedError,
    Passage,
    SendDraft,
    SendLaterError,
    WorkflowRunId,
)

NO_APP = AppId(UUID(int=0))
"""Workflow tool calls belong to no agent; the nil id matches no row."""
NEEDS_CHAT = frozenset({"search_knowledge", "ask_user"})


class ChatWorkflowModels:
    def __init__(self, runner: ChatModelRunner, credentials: ModelCredentials) -> None:
        self._runner = runner
        self._credentials = credentials

    def complete(
        self, workspace_id: WorkspaceId, model: Mapping[str, str], instructions: str, message: str
    ) -> ModelAnswer:
        try:
            credentials = self._credentials.get(workspace_id, model["provider"])
        except ChatNotConfiguredError as error:
            raise NodeFailedError("model_not_configured", "The model's provider has no saved key.") from error
        chunks: list[str] = []

        def sink(event: Any) -> bool:
            if isinstance(event, TextChunk):
                chunks.append(event.text)
            return True

        request = ModelRequest(
            provider=model["provider"],
            model=model["model"],
            credentials=credentials,
            system_prompt=instructions,
            history=[],
            question=message,
        )
        try:
            result = self._runner.run(request, sink)
        except ChatModelError as error:
            raise NodeFailedError(f"model_{error.kind.value}", "The model could not answer.") from error
        return ModelAnswer("".join(chunks), result.usage.input_tokens, result.usage.output_tokens)


class ServiceWorkflowTools:
    def __init__(self, tools: ToolService, audit: AuditLog) -> None:
        self._tools = tools
        self._audit = audit

    def call(
        self, workspace_id: WorkspaceId, run_id: WorkflowRunId, tool: str, arguments: Mapping[str, Any], key: str
    ) -> str:
        definition = next((d for d in self._tools.definitions(workspace_id) if d.name == tool), None)
        if definition is None or definition.admin is not None:
            raise NodeFailedError("tool_not_found", "This tool no longer exists in the workspace.")
        if tool in NEEDS_CHAT or definition.source in (ToolSource.APP, ToolSource.WORKFLOW):
            raise NodeFailedError("tool_needs_chat", "This tool only works in a chat.")
        try:
            arguments = typed_arguments(definition.parameters, arguments)
        except ArgumentTypeError as error:
            raise NodeFailedError("invalid_arguments", str(error)) from error
        context = ToolContext(workspace_id, NO_APP, Requester(), run_id)
        try:
            runnable = self._tools.run_tool(tool, {}, context)
        except ToolsError as error:
            raise NodeFailedError("tool_unavailable", error.message) from error
        outcome = runnable.invoke(ToolCall(key, arguments, idempotency_key=key))
        self._audit.record(
            NewAuditEvent(
                workspace_id=workspace_id,
                actor=AuditActor.SYSTEM,
                action=AuditAction.TOOL_CALL_FAILED if outcome.error_code else AuditAction.TOOL_CALL_SUCCEEDED,
                run_id=run_id,
                tool=tool,
                arguments=arguments,
                arguments_hash=arguments_hash(arguments),
                error_code=outcome.error_code,
                details={"workflow_step": key},
            )
        )
        if outcome.error_code:
            raise NodeFailedError(outcome.error_code, outcome.text or "The tool failed.")
        return outcome.text


class RetrievalWorkflowKnowledge:
    """Searches the bases the workflow's builder chose (spec P4-05, item 8)."""

    def __init__(self, retrieval: RetrievalService) -> None:
        self._retrieval = retrieval

    def search(self, workspace_id: WorkspaceId, request: KnowledgeSearch) -> list[Passage]:
        try:
            kb_ids = [KnowledgeBaseId(UUID(raw)) for raw in request.knowledge_base_ids]
            settings = RetrievalSettings(
                method=RetrievalMethod(request.method),
                fusion_mode=FusionMode(request.fusion_mode),
                vector_weight=request.vector_weight,
                top_k=request.top_k,
                score_threshold=request.score_threshold,
                rerank_enabled=request.rerank_enabled,
                rerank_provider=request.rerank_provider,
                rerank_model=request.rerank_model,
            )
            found = self._retrieval.retrieve_many(
                MultiRetrievalRequest(
                    workspace_id=workspace_id,
                    knowledge_base_ids=kb_ids,
                    requester=Requester(),
                    query=request.query,
                    settings=settings,
                    skip_missing=False,
                )
            )
        except (ValueError, KnowledgeBaseNotFoundError) as error:
            raise NodeFailedError("knowledge_base_not_found", "A knowledge base no longer exists.") from error
        return [Passage(c.document_name, c.content, c.score) for c in found.chunks]


NO_CONNECTION = NodeFailedError("connection_not_found", "The chosen connection no longer exists.")
SEND_FAILURES = {"credentials": "connection_broken", "refused": "send_refused", "unknown": "delivery_outcome_unknown"}


class ConnectionWorkflowChannels:
    """Sends through the workspace's connections; a revoked token also marks the connection on its page."""

    def __init__(self, connections: ConnectionService) -> None:
        self._connections = connections

    def compose(self, workspace_id: WorkspaceId, connection_id: str, draft: SendDraft) -> list[Any]:
        extras = Extras(
            files=tuple(starmap(OutgoingFile, draft.files)),
            as_photo=draft.as_photo,
            caption=draft.caption,
            silent=draft.silent,
            buttons=tuple(tuple(starmap(LinkButton, row)) for row in draft.buttons),
        )
        try:
            messages = self._connections.compose(
                workspace_id, _connection(connection_id), draft.text, extras, markdown=draft.markdown
            )
        except ConnectionNotFoundError as error:
            raise NO_CONNECTION from error
        except ComposeError as error:
            raise NodeFailedError(error.code, error.message) from error
        return [replace(message, mention_everyone=draft.mention_everyone) for message in messages]

    def send(self, workspace_id: WorkspaceId, connection_id: str, chat: str, message: Any) -> str:
        with _named_failures(message):
            return self._connections.deliver(workspace_id, _connection(connection_id), chat, message)

    def replace(self, workspace_id: WorkspaceId, connection_id: str, chat: str, message_id: str, message: Any) -> None:
        with _named_failures(message):
            self._connections.replace_text(workspace_id, _connection(connection_id), chat, message_id, message)


@contextmanager
def _named_failures(message: Any) -> Generator[None]:
    if not isinstance(message, OutgoingMessage):
        raise NodeFailedError("send_unavailable")
    try:
        yield
    except ConnectionNotFoundError as error:
        raise NO_CONNECTION from error
    except ChannelSendError as error:
        if error.kind == "temporary":
            raise SendLaterError(error.message, error.retry_after_seconds) from error
        raise NodeFailedError(SEND_FAILURES[error.kind], error.message) from error


def _connection(connection_id: str) -> ConnectionId:
    try:
        return ConnectionId(UUID(connection_id))
    except ValueError as error:
        raise NO_CONNECTION from error
