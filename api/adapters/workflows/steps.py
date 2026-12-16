"""What workflow steps call outside the run: models, tools, and knowledge (spec P4-05, items 6-8).

They reuse the chat's model runner, the tool registry, and retrieval, so a step behaves as the same call in a chat.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from domain.tools.calls import arguments_hash
from enums.audit import AuditAction, AuditActor
from enums.tools import ToolSource
from libs.caller import AppId, RoleId, WorkspaceId
from services.audit.contracts import AuditLog, NewAuditEvent
from services.chat.contracts import (
    ChatModelError,
    ChatModelRunner,
    ChatNotConfiguredError,
    ModelCredentials,
    ModelRequest,
    TextChunk,
    ToolCall,
)
from services.knowledge.contracts import KnowledgeBaseId, KnowledgeBaseNotFoundError
from services.retrieval.contracts import Requester
from services.retrieval.service import RetrievalService
from services.tools.contracts import ToolContext, ToolsError
from services.tools.service import ToolService
from services.workflows.run_contracts import ModelAnswer, NodeFailedError, Passage, WorkflowRunId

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
        if definition is None:
            raise NodeFailedError("tool_not_found", "This tool no longer exists in the workspace.")
        if tool in NEEDS_CHAT or definition.source is ToolSource.APP:
            raise NodeFailedError("tool_needs_chat", "This tool only works in a chat.")
        context = ToolContext(workspace_id, NO_APP, Requester(role_ids=()), run_id)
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


class RoleOptions(Protocol):
    def list_role_options(self, workspace_id: WorkspaceId) -> Sequence[Any]: ...


class RetrievalWorkflowKnowledge:
    """Searches as every role of the workspace: the workflow's builder chose the bases (spec P4-05, item 8)."""

    def __init__(self, retrieval: RetrievalService, roles: RoleOptions) -> None:
        self._retrieval = retrieval
        self._roles = roles

    def search(
        self, workspace_id: WorkspaceId, knowledge_base_ids: Sequence[str], query: str, top_k: int
    ) -> list[Passage]:
        requester = Requester(role_ids=tuple(RoleId(o.id) for o in self._roles.list_role_options(workspace_id)))
        passages: list[Passage] = []
        for raw in knowledge_base_ids:
            try:
                kb_id = KnowledgeBaseId(UUID(raw))
                found = self._retrieval.retrieve(workspace_id, kb_id, requester, query)
            except (ValueError, KnowledgeBaseNotFoundError) as error:
                raise NodeFailedError("knowledge_base_not_found", "A knowledge base no longer exists.") from error
            passages.extend(Passage(c.document_name, c.content, c.score) for c in found.chunks)
        passages.sort(key=lambda p: p.score, reverse=True)
        return passages[:top_k]
