"""Chat use cases.

`ChatService` runs in the API: it starts runs, reads their events, and stops them.
`ChatRunService` runs in a worker: it executes one run and publishes its events.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from domain.ingestion.text import normalize_text
from domain.prompts.knowledge import Passage, knowledge_block, with_knowledge
from domain.prompts.template import render_prompt
from enums.chat import ChatErrorCode, MessageStatus
from enums.knowledge import RetrievalMode
from enums.providers import ProviderErrorKind
from enums.tools import ToolErrorCode
from libs.caller import AppId, ChatCaller, EndUserCaller
from services.chat.compaction import ConversationMemory
from services.chat.contracts import (
    ERROR_MAP,
    AgentResume,
    ChatConfig,
    ChatConfigSource,
    ChatModelError,
    ChatModelRunner,
    ChatNotConfiguredError,
    ConversationHistory,
    ConversationId,
    ConversationNotFoundError,
    ConversationStore,
    ConversationSummary,
    DecidedCall,
    HistoryDisabledError,
    InvalidQuestionError,
    KnowledgeRetriever,
    MessageGate,
    MessageSource,
    ModelCredentials,
    ModelRequest,
    ModelResult,
    ModelWindows,
    NestedAnswer,
    NestedRun,
    NestedRunStore,
    NewPause,
    NewRun,
    Owner,
    PausedRun,
    PendingCall,
    RefusalLog,
    RunEventStream,
    RunEventWaiter,
    RunId,
    RunLock,
    RunnerEvent,
    RunNotFoundError,
    RunOutcome,
    RunPauses,
    RunQueue,
    RunRecord,
    RunStore,
    RunTool,
    RunToolset,
    RunToolsets,
    StartedRun,
    StopFlags,
    StoredEvent,
    TextChunk,
    ToolCallBegan,
    ToolCallEnded,
    ToolCallRecord,
    ToolCallRefused,
    ToolLimitReachedError,
    ToolNotice,
    ToolOutcome,
    Turn,
)
from services.chat.events import (
    EXCERPT_CHARS,
    InputRequired,
    MessageEnd,
    Retrieval,
    RetrievedSource,
    RunError,
    RunEvent,
    RunStarted,
    Stopped,
    TextDelta,
    ToolCallFinished,
    ToolCallStarted,
    Usage,
)
from services.chat.memory import MAX_TURNS, TokenCounter, memory_budget, reduced, remembered, shortened_summary
from services.chat.query_rewriter import rewrite_query
from services.providers.windows import ASSUMED_CONTEXT_WINDOW
from services.retrieval.contracts import Requester

logger = logging.getLogger(__name__)

MAX_QUESTION_LENGTH = 8000
MAX_CONVERSATION_LIST_LIMIT = 100
TOOL_LIMIT_MESSAGE = "The assistant needed too many steps for this question. Try asking something simpler."
UNEXPECTED_MESSAGE = "Something went wrong. Try again."
LATEST_CONVERSATION = "latest"
MAX_TITLE_LENGTH = 120
MAX_RESUME_ATTEMPTS = 3
"""Workers that may die while continuing one pause before the run fails."""
NO_LONGER_ALLOWED = ToolOutcome.error(
    ToolErrorCode.TOOL_NOT_ALLOWED, "This action was approved, but it is no longer allowed. It was not done."
)
NO_LONGER_AVAILABLE = ToolOutcome.error(
    ToolErrorCode.TOOL_UNAVAILABLE, "This action was approved, but the tool cannot run right now. It was not done."
)


def owner_of(caller: ChatCaller) -> Owner:
    return Owner(
        workspace_id=caller.workspace_id,
        app_id=caller.app_id,
        deployment_id=caller.deployment_id,
        end_user_id=caller.end_user_id,
    )


def prompt_variables(caller: ChatCaller) -> dict[str, str]:
    """Verified values a prompt template may use, as `user.<name>`."""
    attributes = caller.attributes if isinstance(caller, EndUserCaller) else {}
    return {f"user.{name}": value for name, value in attributes.items()}


def conversation_title(question: str) -> str | None:
    """First non-empty line of the normalized question, truncated to `MAX_TITLE_LENGTH`."""
    normalized = normalize_text(question)
    first_line = next((line for line in normalized.split("\n") if line), "")
    return first_line[:MAX_TITLE_LENGTH] or None


@dataclass(frozen=True, slots=True)
class ChatService:
    """Invariant: a caller reads and stops only runs of their own conversations on the same deployment."""

    conversations: ConversationStore
    events: RunEventStream
    stop_flags: StopFlags
    queue: RunQueue
    gate: MessageGate
    waiter: RunEventWaiter
    pauses: RunPauses | None = None
    """Needed only to stop runs that wait for approval (spec P3-07)."""

    def start(
        self,
        caller: ChatCaller,
        conversation_id: ConversationId | Literal["latest"] | None,
        question: str,
        *,
        api_key_id: UUID | None = None,
        scope: str | None = None,
    ) -> StartedRun:
        """Create the run and queue it. `"latest"` continues the caller's most recently updated conversation,
        or starts one when there is none. `scope` keeps the conversations of one user apart by the place they
        write from.

        Raises `InvalidQuestionError`, `ConversationNotFoundError`, `RateLimitedError`, or `TooManyActiveRunsError`.
        """
        text = question.strip()
        if not text or len(text) > MAX_QUESTION_LENGTH:
            raise InvalidQuestionError
        owner = owner_of(caller)
        if conversation_id == LATEST_CONVERSATION:
            conversation_id = self.conversations.latest_conversation(owner, scope)
        elif conversation_id is not None and not self.conversations.conversation_exists(owner, conversation_id):
            raise ConversationNotFoundError
        self.gate.check_message(owner, api_key_id=api_key_id)
        if conversation_id is None:
            conversation_id = self.conversations.start_conversation(owner, title=conversation_title(text), scope=scope)
        run = NewRun(query=text, variables=prompt_variables(caller))
        run_id = self.conversations.create_run(owner, conversation_id, run)
        read_from = self.events.position(run_id)
        self.queue.enqueue(run_id)
        return StartedRun(run_id=run_id, conversation_id=conversation_id, read_from=read_from)

    def run(self, caller: ChatCaller, run_id: RunId) -> RunRecord:
        """The run, if it belongs to the caller on this deployment. Raises `RunNotFoundError`."""
        return self.conversations.get_run(owner_of(caller), run_id)

    def position(self, run_id: RunId) -> str:
        """Where the run's events end now; read after it to see only what comes next."""
        return self.events.position(run_id)

    async def wait_for_events(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        """Events after `after`, awaited without holding a thread.

        Call `run()` first: this does not check ownership on every poll.
        """
        return await self.waiter.wait(run_id, after, block_ms)

    def stop(self, caller: ChatCaller, run_id: RunId) -> None:
        """A running run stops at its worker's next check; a waiting one, which has no worker, stops now."""
        self.conversations.get_run(owner_of(caller), run_id)
        self.stop_flags.request_stop(run_id)
        if self.pauses is not None:
            self.pauses.cancel(run_id)

    def list_conversations(self, caller: ChatCaller, limit: int = 50) -> list[ConversationSummary]:
        owner = self._require_history_owner(caller)
        return self.conversations.list_conversations(owner, max(1, min(limit, MAX_CONVERSATION_LIST_LIMIT)))

    def conversation_history(self, caller: ChatCaller, conversation_id: ConversationId) -> ConversationHistory:
        """With each message's answered questions (spec P4-01, item 11)."""
        owner = self._require_history_owner(caller)
        history = self.conversations.get_conversation_history(owner, conversation_id)
        if self.pauses is None:
            return history
        asked = self.pauses.answered_questions([m.run_id for m in history.messages])
        messages = tuple(replace(m, questions=asked.get(m.run_id, ())) for m in history.messages)
        return replace(history, messages=messages)

    def delete_conversation(self, caller: ChatCaller, conversation_id: ConversationId) -> None:
        owner = self._require_history_owner(caller)
        if self.pauses is not None and self.conversations.conversation_exists(owner, conversation_id):
            self.pauses.cancel_conversation(conversation_id)
        self.conversations.delete_conversation(owner, conversation_id)

    def _require_history_owner(self, caller: ChatCaller) -> Owner:
        owner = owner_of(caller)
        if not self.conversations.is_history_enabled(owner):
            raise HistoryDisabledError
        return owner


def _rough_tokens(text: str) -> int:
    return len(text) // 2 + 1


@dataclass(frozen=True, slots=True)
class ChatRunService:
    """Executes one run.

    Invariants:
    - A run executes at most once: the worker must claim it (PENDING → RUNNING) first.
    - A run that waits for approval continues as the same run, with the prompt and model it began with. One worker
      at a time continues it, under the run's lock; a call that was already made is not made again (`ToolLedger`).
    - Every claimed run ends with exactly one terminal event and a terminal status, even on failure.
    - The message row is written before the terminal event is published.
    """

    runs: RunStore
    configs: ChatConfigSource
    credentials: ModelCredentials
    model: ChatModelRunner
    knowledge: KnowledgeRetriever
    events: RunEventStream
    stop_flags: StopFlags
    clock: Callable[[], datetime]
    nested: NestedRunStore | None = None
    """Needed only to call other apps as tools (spec P3-04)."""
    toolsets: RunToolsets | None = None
    """What tools a run gets (spec P3-06); None gives every run none."""
    pauses: RunPauses | None = None
    """Waiting for approval (spec P3-07); None refuses every call that needs it."""
    lock: RunLock | None = None
    """Set together with `pauses`."""
    refusals: RefusalLog | None = None
    windows: ModelWindows | None = None
    """How much each model accepts; None assumes a small window."""
    count_tokens: TokenCounter = _rough_tokens
    memory: ConversationMemory | None = None
    """Summaries of long conversations; None only leaves old turns out."""

    def execute(self, run_id: RunId) -> None:
        run = self.runs.load(run_id)
        if run is None or not self.runs.claim(run_id):
            return
        started = time.monotonic()
        self.events.publish(run.run_id, RunStarted(**self._meta(run)))
        self._guarded(run, started, lambda: self._answer(run, started))

    def resume(self, run_id: RunId) -> bool:
        """Continue a waiting run whose requests are all decided; does nothing when there is none.

        False when another worker holds the run: it may have died, so the task should try again later.
        """
        if self.pauses is None or self.lock is None:
            return True
        with self.lock.hold(run_id) as held:
            if not held:
                return False
            paused = self.pauses.claim(run_id)
            if paused is None:
                return True
            run, started = paused.run, time.monotonic()
            if paused.attempts > MAX_RESUME_ATTEMPTS:
                self._fail(run, started, ChatErrorCode.INTERNAL_ERROR, 500, UNEXPECTED_MESSAGE)
                return True
            try:
                self._guarded(run, started, lambda: self._continue(paused, started))
            except Exception:
                self.fail_unexpectedly(run_id)
                raise
            return True

    def _guarded(self, run: RunRecord, started: float, action: Callable[[], None]) -> None:
        """Expected failures end the run with their own error event."""
        try:
            action()
        except ChatNotConfiguredError:
            self._fail(run, started, ChatErrorCode.NOT_CONFIGURED, 503, ChatNotConfiguredError.message)
        except ChatModelError as error:
            self._fail(run, started, *_failure(run.run_id, error))

    def run_nested(self, request: NestedRun) -> NestedAnswer:
        """Run another app as a tool: a fresh conversation on its hidden `app_tool` deployment, executed here,
        in the calling run's worker, not through the queue (spec P3-04, item 10).

        The called app sees only `request.question`, answers with its own prompt, model, and knowledge, and
        stores its run linked to `request.parent_run_id`. The run always ends: an
        unexpected error fails it before the error propagates to the calling tool.
        """
        if self.nested is None:
            raise ChatNotConfiguredError
        owner = request.owner
        conversation_id = self.nested.start_conversation(owner, conversation_title(request.question))
        run_id = self.nested.create_run(
            owner,
            conversation_id,
            NewRun(
                query=request.question,
                variables={},
                parent_run_id=request.parent_run_id,
            ),
        )
        try:
            self.execute(run_id)
        finally:
            self.fail_unexpectedly(run_id)
        run = self.runs.load(run_id)
        if run is None:
            raise RunNotFoundError
        return NestedAnswer(
            run_id=run_id, status=run.status, answer=run.answer, error_code=run.error_code, sources=run.sources
        )

    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]:
        """The apps from `run_id` up to the run an end user started; empty without nested-run support."""
        return self.nested.app_chain(run_id) if self.nested is not None else ()

    def fail_unexpectedly(self, run_id: RunId) -> None:
        """Called by the task adapter when `execute` raised an unexpected error: end the run as failed.

        No-op when the run already ended, so the one-terminal-event invariant holds.
        """
        run = self.runs.load(run_id)
        if run is None or run.status is not MessageStatus.RUNNING:
            return
        self._fail(run, time.monotonic(), ChatErrorCode.INTERNAL_ERROR, 500, UNEXPECTED_MESSAGE)

    def _toolset(self, run: RunRecord) -> AbstractContextManager[RunToolset]:
        return nullcontext(RunToolset()) if self.toolsets is None else self.toolsets.open(run, _requester(run))

    def _answer(self, run: RunRecord, started: float) -> None:
        config = self.configs.resolve(run.owner)
        credentials = self.credentials.get(run.owner.workspace_id, config.provider)
        summary, history = self.memory.recall(run, config) if self.memory else ("", self.runs.history(run, MAX_TURNS))
        sources, show_sources = self._retrieve(run, config, credentials, history)
        block = knowledge_block(
            [
                Passage(
                    s.document_name,
                    s.page,
                    s.content,
                    document_id=str(s.document_id) if s.document_id is not None else None,
                    position=s.segment_position,
                )
                for s in sources
            ]
        )
        template, extra = with_knowledge(config.prompt_template, block)
        window = self._window(run, config.provider, config.model)
        budget = memory_budget(config.memory_tokens, window)
        summary = shortened_summary(summary, budget, self.count_tokens)
        request = ModelRequest(
            provider=config.provider,
            model=config.model,
            credentials=credentials,
            system_prompt=render_prompt(template, {**run.variables, **extra}),
            history=history,
            question=run.query,
            history_summary=summary,
            history_budget=budget - (self.count_tokens(summary) if summary else 0),
            context_window=window,
        )
        self._converse(replace(run, sources=sources), request, config.prompt_version, show_sources, started)

    def _window(self, run: RunRecord, provider: str, model: str) -> int:
        if self.windows is None:
            return ASSUMED_CONTEXT_WINDOW
        return self.windows.window(run.owner.workspace_id, provider, model)

    def _continue(self, paused: PausedRun, started: float) -> None:
        run = paused.run
        request = ModelRequest(
            provider=paused.provider,
            model=paused.model,
            credentials=self.credentials.get(run.owner.workspace_id, paused.provider),
            system_prompt=paused.system_prompt,
            history=[],
            question="",
            resume=AgentResume(paused.agent_state, paused.decisions),
            context_window=self._window(run, paused.provider, paused.model),
        )
        self._converse(run, request, paused.prompt_version, paused.show_sources, started)

    def _converse(
        self, run: RunRecord, request: ModelRequest, prompt_version: int | None, show_sources: bool, started: float
    ) -> None:
        """Run the agent loop until it answers, stops, or waits. What `run` already holds (text, sources, and tool
        calls from before a pause) is kept, and the rest is added to it."""
        sources = run.sources
        chunks = [run.answer]
        labels = {d.tool: d.label for d in request.resume.decisions} if request.resume else {}
        positions: dict[str, int] = {}
        toolset = RunToolset()

        def on_event(event: RunnerEvent) -> bool:
            nonlocal sources
            if isinstance(event, ToolCallRefused):
                if self.refusals is not None:
                    self.refusals.call_refused(run, event.record)
            elif isinstance(event, TextChunk) or toolset.show_activity:
                self.events.publish(run.run_id, self._stream_event(run, event, labels))
            if isinstance(event, TextChunk):
                chunks.append(event.text)
            if isinstance(event, ToolCallBegan):
                positions[event.call_id] = sum(len(chunk) for chunk in chunks)
            if isinstance(event, ToolCallEnded) and event.sources:
                sources = merged_sources(sources, event.sources)
                shown = [shown_source(source) for source in sources] if show_sources else []
                self.events.publish(run.run_id, Retrieval(**self._meta(run), sources=shown))
            return not self.stop_flags.is_stop_requested(run.run_id)

        try:
            with self._toolset(run) as toolset:
                labels |= {tool.name: tool.label for tool in toolset.tools}
                names = {tool.name for tool in toolset.tools}
                offered = replace(
                    request,
                    history=remembered(request.history, names, request.history_budget, self.count_tokens),
                    tools=toolset.tools,
                    should_stop=lambda: self.stop_flags.is_stop_requested(run.run_id),
                    max_tool_calls=toolset.max_tool_calls,
                    can_pause=self.pauses is not None and run.parent_run_id is None and prompt_version is not None,
                    resume=_still_allowed(request.resume, toolset),
                )
                result = self._ask_model(run, offered, on_event)
        except (ToolLimitReachedError, ChatModelError) as error:
            self._fail(
                replace(run, usage=error.usage if error.usage != Usage() else run.usage),
                started,
                *_failure(run.run_id, error),
                sources=sources,
                answer="".join(chunks),
                tool_calls=_placed(error.tool_calls, labels, positions),
                tool_notices=toolset.notices,
            )
            return
        outcome = RunOutcome(
            usage=result.usage,
            latency_ms=run.latency_ms + _elapsed_ms(started),
            provider=request.provider,
            model=request.model,
            prompt_version=prompt_version,
            sources=sources,
            tool_calls=(*run.tool_calls, *_placed(result.tool_calls, labels, positions)),
            tool_notices=toolset.notices,
        )
        answer = "".join(chunks)
        if result.pending and not self.stop_flags.is_stop_requested(run.run_id):
            self._wait(
                NewPause(
                    run=run,
                    answer=answer,
                    outcome=outcome,
                    agent_state=result.state or {},
                    system_prompt=request.system_prompt,
                    show_sources=show_sources,
                    calls=_with_tools(result, toolset),
                )
            )
            return
        status = MessageStatus.SUCCEEDED if result.completed else MessageStatus.STOPPED
        self.runs.finish(run.run_id, status, answer, outcome)
        end: RunEvent = (
            MessageEnd(**self._meta(run), usage=result.usage, latency_ms=outcome.latency_ms)
            if result.completed
            else Stopped(**self._meta(run))
        )
        self.events.publish(run.run_id, end)
        self._compact_later(run, status)

    def _ask_model(self, run: RunRecord, request: ModelRequest, on_event: Callable[[RunnerEvent], bool]) -> ModelResult:
        """Once more with a shorter history when the model refuses the prompt as too long, unless something already
        happened that a second try would repeat."""
        started = False

        def listen(event: RunnerEvent) -> bool:
            nonlocal started
            started = True
            return on_event(event)

        try:
            return self.model.run(request, listen)
        except ChatModelError as error:
            earlier = request.history or request.history_summary
            if error.kind is not ProviderErrorKind.CONTEXT_TOO_LONG or started or not earlier:
                raise
            logger.warning("chat run %s: the prompt was too long, trying a shorter history", run.run_id)
        summary, history = reduced(request.history_summary, request.history, self.count_tokens)
        return self.model.run(replace(request, history_summary=summary, history=history), on_event)

    def _compact_later(self, run: RunRecord, status: MessageStatus) -> None:
        """The answer is out: whatever goes wrong here must not turn it into a failure."""
        if self.memory is None or status is not MessageStatus.SUCCEEDED:
            return
        try:
            self.memory.consider(run)
        except Exception:
            logger.exception("chat run %s ended but its conversation could not be checked for a summary", run.run_id)

    def _wait(self, pause: NewPause) -> None:
        """Store the run as waiting, then say so. The worker's task ends here."""
        if self.pauses is None:
            raise RuntimeError("the model runner paused a run that cannot wait")
        run = pause.run
        requests = self.pauses.pause(pause)
        if not requests:
            return
        self.events.publish(run.run_id, InputRequired(**self._meta(run), requests=list(requests)))
        if self.stop_flags.is_stop_requested(run.run_id):  # asked between the last check and the pause
            self.pauses.cancel(run.run_id)

    def _retrieve(
        self, run: RunRecord, config: ChatConfig, credentials: Mapping[str, str], history: Sequence[Turn]
    ) -> tuple[tuple[MessageSource, ...], bool]:
        """Search the app's knowledge bases when automatic retrieval is active; skip in agent-driven mode.

        Returns the sources and whether the app shows them to the end user."""
        policy = self.knowledge.retrieval_policy(run.owner.workspace_id, run.owner.app_id)
        if not policy.has_knowledge or policy.retrieval_mode is RetrievalMode.AGENT_DRIVEN:
            return (), policy.show_sources
        search_query = (
            rewrite_query(self.model, config, credentials, history, run.query)
            if policy.query_rewrite_enabled and history
            else run.query
        )
        result = self.knowledge.retrieve_for_app(
            run.owner.workspace_id, run.owner.app_id, _requester(run), search_query
        )
        sources = tuple(
            MessageSource(
                position=position,
                knowledge_base_id=chunk.knowledge_base_id,
                document_id=chunk.document_id,
                document_name=chunk.document_name,
                segment_id=chunk.segment_id,
                page=chunk.page,
                score=chunk.score,
                content=chunk.content,
                segment_position=chunk.position if chunk.document_id is not None else None,
            )
            for position, chunk in enumerate(result.chunks, start=1)
        )
        if result.searched:
            shown = [shown_source(source) for source in sources] if result.show_sources else []
            self.events.publish(run.run_id, Retrieval(**self._meta(run), sources=shown))
        return sources, result.show_sources

    def _fail(  # noqa: PLR0913 - the failure's code, status, and message, plus what the run produced before it
        self,
        run: RunRecord,
        started: float,
        code: ChatErrorCode,
        status: int,
        message: str,
        *,
        answer: str | None = None,
        sources: tuple[MessageSource, ...] | None = None,
        tool_calls: tuple[ToolCallRecord, ...] = (),
        tool_notices: tuple[ToolNotice, ...] = (),
    ) -> None:
        """What a resumed run stored before its pause stays on the message."""
        outcome = RunOutcome(
            usage=run.usage,
            latency_ms=run.latency_ms + _elapsed_ms(started),
            error_code=code.value,
            sources=run.sources if sources is None else sources,
            tool_calls=(*run.tool_calls, *tool_calls),
            tool_notices=tool_notices,
        )
        self.runs.finish(run.run_id, MessageStatus.FAILED, run.answer if answer is None else answer, outcome)
        self.events.publish(run.run_id, RunError(**self._meta(run), code=code, status=status, message=message))

    def _stream_event(
        self, run: RunRecord, event: TextChunk | ToolCallBegan | ToolCallEnded, labels: Mapping[str, str | None]
    ) -> RunEvent:
        meta = self._meta(run)
        match event:
            case TextChunk(text=text):
                return TextDelta(**meta, text=text)
            case ToolCallBegan(call_id=call_id, tool=tool):
                return ToolCallStarted(**meta, call_id=call_id, tool=tool, label=labels.get(tool))
            case ToolCallEnded(call_id=call_id, tool=tool, status=status, error_code=error_code):
                label = labels.get(tool)
                return ToolCallFinished(
                    **meta, call_id=call_id, tool=tool, label=label, status=status, error_code=error_code
                )

    def _meta(self, run: RunRecord) -> dict[str, Any]:
        return {"run_id": run.run_id, "conversation_id": run.conversation_id, "created_at": self.clock()}


def _placed(
    calls: tuple[ToolCallRecord, ...], labels: Mapping[str, str | None], positions: Mapping[str, int]
) -> tuple[ToolCallRecord, ...]:
    """The calls with what the chat needs to show them again later: their label and their place in the answer."""
    return tuple(replace(c, label=labels.get(c.tool), position=positions.get(c.call_id, 0)) for c in calls)


def _with_tools(result: ModelResult, toolset: RunToolset) -> tuple[tuple[PendingCall, RunTool], ...]:
    """Each pending call with its tool: one that asks a question, or one with approval terms."""
    offered = {tool.name: tool for tool in toolset.tools}
    calls = tuple(
        (call, found)
        for call in result.pending
        if (found := offered.get(call.tool)) is not None and (call.ask is not None or found.approval is not None)
    )
    if len(calls) != len(result.pending):
        raise RuntimeError("a pending call has no approval terms and asks nothing")
    return calls


def _still_allowed(resume: AgentResume | None, toolset: RunToolset) -> AgentResume | None:
    """Policies may have changed while the run waited: an approved call of a tool the run is no longer offered is
    refused (spec P3-07, item 6)."""
    if resume is None:
        return None
    offered = {tool.name for tool in toolset.tools}
    broken = tuple(notice.subject for notice in toolset.notices)

    def judged(call: DecidedCall) -> DecidedCall:
        if call.refusal is not None or call.tool in offered:
            return call
        unavailable = any(call.tool == subject or call.tool.startswith(f"{subject}__") for subject in broken)
        return replace(call, refusal=NO_LONGER_AVAILABLE if unavailable else NO_LONGER_ALLOWED)

    return replace(resume, decisions=tuple(judged(call) for call in resume.decisions))


def _requester(run: RunRecord) -> Requester:
    """Who asks, from the message row: the verified claims captured when the run started."""
    claims = {k.removeprefix("user."): v for k, v in run.variables.items() if k.startswith("user.")}
    subject = claims.pop("id", None)
    return Requester(subject=subject, attributes=claims)


def merged_sources(current: tuple[MessageSource, ...], found: tuple[MessageSource, ...]) -> tuple[MessageSource, ...]:
    """`current` followed by the chunks of `found` it does not hold yet, numbered on from the last position.

    A chunk is the same when it has the same knowledge base and segment, or, for external records
    without a segment, the same knowledge base, document name, and content.
    """
    seen = {_source_key(source) for source in current}
    merged = list(current)
    for source in found:
        key = _source_key(source)
        if key in seen:
            continue
        seen.add(key)
        merged.append(replace(source, position=len(merged) + 1))
    return tuple(merged)


def _source_key(source: MessageSource) -> tuple[object, ...]:
    if source.segment_id is not None:
        return (source.knowledge_base_id, source.segment_id)
    return (source.knowledge_base_id, source.document_name, source.content)


def shown_source(source: MessageSource) -> RetrievedSource:
    """A stored source as end users see it: an excerpt instead of the whole chunk."""
    return RetrievedSource(
        position=source.position,
        knowledge_base_id=source.knowledge_base_id,
        document_id=source.document_id,
        document_name=source.document_name,
        segment_id=source.segment_id,
        page=source.page,
        score=source.score,
        excerpt=source.content[:EXCERPT_CHARS],
    )


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _failure(run_id: RunId, error: ToolLimitReachedError | ChatModelError) -> tuple[ChatErrorCode, int, str]:
    """The code, status, and message the user sees. Why the model failed is only logged, for the admin."""
    if isinstance(error, ToolLimitReachedError):
        return ChatErrorCode.TOOL_LIMIT_REACHED, 422, TOOL_LIMIT_MESSAGE
    logger.warning("chat run %s failed at the model (%s): %.500s", run_id, error.kind, error.__cause__)
    return ERROR_MAP[error.kind]
