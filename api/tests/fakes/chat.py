"""Fakes for the chat slice: a scripted streaming model and in-memory stores."""

import re
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from uuid import uuid4

from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, DeltaToolCalls, FunctionModel

from domain.knowledge.properties import InvalidPropertyError, PropertyCondition, PropertyField
from enums.chat import MessageStatus
from enums.providers import ProviderErrorKind
from libs.caller import AppId, WorkspaceId
from services.apps.contracts import AppNotFoundError
from services.chat.contracts import (
    ChatConfig,
    ChatModelError,
    ChatNotConfiguredError,
    ConversationHistory,
    ConversationId,
    ConversationNotFoundError,
    ConversationSummary,
    ModelRequest,
    ModelResult,
    NewRun,
    Owner,
    RunId,
    RunnerEvent,
    RunNotFoundError,
    RunOutcome,
    RunRecord,
    StoredEvent,
    StoredMessage,
    TextChunk,
    ToolCallRecord,
    ToolLimitReachedError,
    Turn,
)
from services.chat.events import RunEvent, Usage
from services.retrieval.contracts import (
    AppRetrievalPolicy,
    AppRetrievalResult,
    DocumentContextRequest,
    KnowledgeBaseSummary,
    Requester,
    RetrievedChunk,
)

CITE_ALL = "{cite all}"


def cite_all(prompt: str) -> str:
    return "".join(f"[src:{ref}]" for ref in dict.fromkeys(re.findall(r'<source id="([0-9a-f]{6})"', prompt)))


def scripted_model(chunks: list[str]) -> Callable[..., Model]:
    """A model factory whose model streams `chunks`; `CITE_ALL` in one cites every source of the prompt."""

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        for chunk in chunks:
            yield chunk.replace(CITE_ALL, cite_all(f"{messages} {info.instructions}"))

    return lambda provider, model, credentials, http_client: FunctionModel(stream_function=stream)


@dataclass
class ScriptedRunner:
    """`ChatModelRunner` fake: emits chunks, honors stop requests, or raises a provider error."""

    chunks: list[str] = field(default_factory=lambda: ["Hello", " there"])
    error: ProviderErrorKind | None = None
    requests: list[ModelRequest] = field(default_factory=list)
    script: list[RunnerEvent] | None = None
    """When set, these events are sent instead of `chunks` (to fake tool calls)."""
    tool_calls: tuple[ToolCallRecord, ...] = ()
    limit_reached: bool = False

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        self.requests.append(request)
        if self.error and self.script is None:
            raise ChatModelError(self.error)
        if self.script is not None:
            for event in self.script:
                sink(event)
            if self.error:
                raise ChatModelError(self.error, self.tool_calls)
            if self.limit_reached:
                raise ToolLimitReachedError(self.tool_calls, Usage())
            return ModelResult(usage=Usage(input_tokens=9, output_tokens=3), completed=True, tool_calls=self.tool_calls)
        for chunk in self.chunks:
            if not sink(TextChunk(text=chunk.replace(CITE_ALL, cite_all(request.system_prompt)))):
                return ModelResult(usage=Usage(input_tokens=5, output_tokens=1), completed=False)
        return ModelResult(usage=Usage(input_tokens=5, output_tokens=len(self.chunks)), completed=True)


class InMemoryChatStore:
    """Implements `ConversationStore` and `RunStore`."""

    def __init__(self) -> None:
        self.conversations: dict[ConversationId, Owner] = {}
        self.titles: dict[ConversationId, str | None] = {}
        self.scopes: dict[ConversationId, str | None] = {}
        self.runs: dict[RunId, RunRecord] = {}
        self.outcomes: dict[RunId, RunOutcome] = {}
        self.history_enabled = True
        self.parents: dict[RunId, RunId | None] = {}

    def start_conversation(self, owner: Owner, title: str | None = None, scope: str | None = None) -> ConversationId:
        conversation_id = ConversationId(uuid4())
        self.conversations[conversation_id] = owner
        self.titles[conversation_id] = title
        self.scopes[conversation_id] = scope
        return conversation_id

    def conversation_exists(self, owner: Owner, conversation_id: ConversationId) -> bool:
        return self.conversations.get(conversation_id) == owner

    def latest_conversation(self, owner: Owner, scope: str | None = None) -> ConversationId | None:
        owned = [cid for cid, c_owner in self.conversations.items() if c_owner == owner and self.scopes[cid] == scope]
        return owned[-1] if owned else None

    def create_run(self, owner: Owner, conversation_id: ConversationId, run: NewRun) -> RunId:
        run_id = run.id or RunId(uuid4())
        self.runs[run_id] = RunRecord(
            run_id=run_id,
            conversation_id=conversation_id,
            owner=owner,
            query=run.query,
            variables=dict(run.variables),
            status=MessageStatus.PENDING,
            answer="",
            error_code=None,
            attachment_file_ids=run.attachment_file_ids,
        )
        self.parents[run_id] = run.parent_run_id
        return run_id

    def get_run(self, owner: Owner, run_id: RunId) -> RunRecord:
        run = self.runs.get(run_id)
        if run is None or run.owner != owner:
            raise RunNotFoundError
        return run

    def is_history_enabled(self, owner: Owner) -> bool:
        return self.history_enabled

    def list_conversations(self, owner: Owner, limit: int) -> list[ConversationSummary]:
        now = datetime.now(UTC)
        items = [
            ConversationSummary(id=cid, title=self.titles.get(cid), created_at=now, updated_at=now)
            for cid, c_owner in self.conversations.items()
            if c_owner == owner
        ]
        return list(reversed(items))[:limit]

    def get_conversation_history(self, owner: Owner, conversation_id: ConversationId) -> ConversationHistory:
        if self.conversations.get(conversation_id) != owner:
            raise ConversationNotFoundError
        now = datetime.now(UTC)
        summary = ConversationSummary(
            id=conversation_id, title=self.titles.get(conversation_id), created_at=now, updated_at=now
        )
        messages = tuple(
            StoredMessage(
                run_id=r.run_id,
                query=r.query,
                answer=r.answer,
                status=r.status,
                error_code=r.error_code,
                sources=r.sources,
                created_at=now,
            )
            for r in self.runs.values()
            if r.conversation_id == conversation_id and r.owner == owner
        )
        return ConversationHistory(conversation=summary, messages=messages)

    def delete_conversation(self, owner: Owner, conversation_id: ConversationId) -> None:
        if self.conversations.get(conversation_id) != owner:
            raise ConversationNotFoundError
        del self.conversations[conversation_id]
        self.titles.pop(conversation_id, None)
        for rid in [rid for rid, r in self.runs.items() if r.conversation_id == conversation_id]:
            del self.runs[rid]

    def load(self, run_id: RunId) -> RunRecord | None:
        return self.runs.get(run_id)

    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]:
        chain: list[AppId] = []
        current: RunId | None = run_id
        while current is not None and current in self.runs:
            chain.append(self.runs[current].owner.app_id)
            current = self.parents.get(current)
        return tuple(chain)

    def claim(self, run_id: RunId) -> bool:
        run = self.runs[run_id]
        if run.status is not MessageStatus.PENDING:
            return False
        self.runs[run_id] = replace(run, status=MessageStatus.RUNNING)
        return True

    def history(self, run: RunRecord, limit: int, *, after: RunId | None = None, settled: bool = False) -> list[Turn]:
        del settled
        done = [
            r
            for r in self.runs.values()
            if r.conversation_id == run.conversation_id and r.status is MessageStatus.SUCCEEDED
        ]
        turns = [Turn(query=r.query, answer=r.answer, run_id=r.run_id) for r in done]
        start = next((i + 1 for i, turn in enumerate(turns) if turn.run_id == after), 0)
        return turns[start:][-limit:]

    def finish(self, run_id: RunId, status: MessageStatus, answer: str, result: RunOutcome) -> None:
        run = self.runs[run_id]
        if run.status is MessageStatus.RUNNING:
            self.runs[run_id] = replace(
                run, status=status, answer=answer, error_code=result.error_code, sources=result.sources
            )
            self.outcomes[run_id] = result


class FixedConfig:
    def __init__(self, config: ChatConfig | None) -> None:
        self.config = config

    def resolve(self, owner: object) -> ChatConfig:
        if self.config is None:
            raise ChatNotConfiguredError
        return self.config


class FixedCredentials:
    def get(self, workspace_id: object, provider: str) -> Mapping[str, str]:
        return {"api_key": "test"}


class InMemoryEvents:
    def __init__(self) -> None:
        self.streams: dict[RunId, list[StoredEvent]] = {}

    def position(self, run_id: RunId) -> str:
        events = self.streams.get(run_id, [])
        return events[-1].event_id if events else "0-0"

    def publish(self, run_id: RunId, event: RunEvent) -> str:
        events = self.streams.setdefault(run_id, [])
        event_id = f"{len(events) + 1}-0"
        events.append(StoredEvent(event_id=event_id, event=event))
        return event_id

    def read(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        events = self.streams.get(run_id, [])
        index = next((i + 1 for i, e in enumerate(events) if e.event_id == after), 0)
        return events[index:]

    async def wait(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        return self.read(run_id, after, block_ms)

    def types(self, run_id: RunId) -> list[str]:
        return [stored.event.type for stored in self.streams.get(run_id, [])]


class MemoryStopFlags:
    def __init__(self) -> None:
        self.stopped: set[RunId] = set()

    def request_stop(self, run_id: RunId) -> None:
        self.stopped.add(run_id)

    def is_stop_requested(self, run_id: RunId) -> bool:
        return run_id in self.stopped


@dataclass
class RecordingQueue:
    queued: list[RunId] = field(default_factory=list)

    def enqueue(self, run_id: RunId) -> None:
        self.queued.append(run_id)


class FixedKnowledge:
    """Implements `KnowledgeRetriever` (and the knowledge tool's port): returns the same result and records who asked.

    `bases` stands for what `readable_knowledge_bases` finds for whoever asks; `app_missing` makes it
    raise `AppNotFoundError` instead.
    """

    def __init__(
        self,
        result: AppRetrievalResult | None = None,
        bases: Sequence[KnowledgeBaseSummary] = (),
        app_missing: bool = False,
        context_chunks: Sequence[RetrievedChunk] = (),
        policy: AppRetrievalPolicy | None = None,
    ) -> None:
        self.result = result or AppRetrievalResult()
        self.bases = list(bases)
        self.app_missing = app_missing
        self.context_chunks = list(context_chunks)
        self.policy = policy or AppRetrievalPolicy(
            has_knowledge=self.result.searched or bool(self.result.chunks) or bool(self.bases),
            show_sources=self.result.show_sources,
            query_rewrite_enabled=False,
        )
        self.asked: list[Requester] = []
        self.queries: list[str] = []
        self.listed_for: list[Requester] = []
        self.filters: list[tuple[PropertyCondition, ...]] = []
        self.refuse_filters: str | None = None
        self.context_requests: list[DocumentContextRequest] = []

    def retrieval_policy(self, workspace_id: WorkspaceId, app_id: AppId) -> AppRetrievalPolicy:
        del workspace_id, app_id
        return self.policy

    def readable_knowledge_bases(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester
    ) -> list[KnowledgeBaseSummary]:
        self.listed_for.append(requester)
        if self.app_missing:
            raise AppNotFoundError
        return list(self.bases)

    def filterable_fields(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[PropertyField, ...]:
        del workspace_id, app_id
        if self.app_missing:
            raise AppNotFoundError
        return tuple(f.field for base in self.bases for f in base.fields)

    def read_document_context(self, request: DocumentContextRequest) -> list[RetrievedChunk]:
        self.context_requests.append(request)
        return list(self.context_chunks)

    def retrieve_for_app(
        self,
        workspace_id: WorkspaceId,
        app_id: AppId,
        requester: Requester,
        query: str,
        filters: Sequence[PropertyCondition] = (),
    ) -> AppRetrievalResult:
        del workspace_id, app_id
        if self.refuse_filters is not None:
            raise InvalidPropertyError(self.refuse_filters)
        self.filters.append(tuple(filters))
        self.asked.append(requester)
        self.queries.append(query)
        return self.result
