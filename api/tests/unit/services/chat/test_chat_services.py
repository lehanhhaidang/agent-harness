"""Chat run rules with fakes: start, ownership, exactly one terminal event, stop, failures."""

from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from enums.chat import ChatErrorCode, MessageStatus, ToolCallStatus
from enums.knowledge import RetrievalMode
from enums.providers import ProviderErrorKind
from libs.caller import AnonymousCaller, AppId, DeploymentId, EndUserCaller, EndUserId, WorkspaceId
from services.chat.citations import ref_of
from services.chat.contracts import (
    AnsweredQuestion,
    ChatConfig,
    ChatModelError,
    ConversationId,
    ConversationNotFoundError,
    HistoryDisabledError,
    InvalidQuestionError,
    MessageSource,
    ModelRequest,
    ModelResult,
    NestedRun,
    NewPause,
    Owner,
    PausedRun,
    RunId,
    RunnerEvent,
    RunNotFoundError,
    RunRecord,
    RunTool,
    RunToolset,
    TextChunk,
    ToolCallBegan,
    ToolCallEnded,
    ToolCallRecord,
    ToolNotice,
    ToolOutcome,
)
from services.chat.events import EXCERPT_CHARS, InputRequest, Retrieval, RunError
from services.chat.service import ChatRunService, ChatService
from services.knowledge.contracts import DocumentId, KnowledgeBaseId, SegmentId
from services.retrieval.contracts import AppRetrievalPolicy, AppRetrievalResult, Requester, RetrievedChunk
from tests.fakes.chat import (
    FixedConfig,
    FixedCredentials,
    FixedKnowledge,
    InMemoryChatStore,
    InMemoryEvents,
    MemoryStopFlags,
    RecordingQueue,
    ScriptedRunner,
)
from tests.fakes.rate_limits import OpenGate

CONFIG = ChatConfig(prompt_template="You help {{user.name}}.", prompt_version=3, provider="p", model="m")
WORKSPACE, APP, DEPLOYMENT = WorkspaceId(uuid4()), AppId(uuid4()), DeploymentId(uuid4())


def user(name: str = "An", deployment_id: DeploymentId = DEPLOYMENT) -> EndUserCaller:
    return EndUserCaller(
        workspace_id=WORKSPACE,
        app_id=APP,
        deployment_id=deployment_id,
        end_user_id=EndUserId(uuid4()),
        attributes={"name": name},
    )


class Harness:
    def __init__(
        self,
        runner: ScriptedRunner | None = None,
        config: ChatConfig | None = CONFIG,
        knowledge: FixedKnowledge | None = None,
    ) -> None:
        self.store, self.events, self.flags, self.queue = (
            InMemoryChatStore(),
            InMemoryEvents(),
            MemoryStopFlags(),
            RecordingQueue(),
        )
        self.runner = runner or ScriptedRunner()
        self.knowledge = knowledge or FixedKnowledge()
        self.gate = OpenGate()
        self.chat = ChatService(
            conversations=self.store,
            events=self.events,
            stop_flags=self.flags,
            queue=self.queue,
            gate=self.gate,
            waiter=self.events,
        )
        self.worker = ChatRunService(
            runs=self.store,
            configs=FixedConfig(config),
            credentials=FixedCredentials(),
            model=self.runner,
            knowledge=self.knowledge,
            events=self.events,
            stop_flags=self.flags,
            clock=lambda: datetime(2026, 1, 1, tzinfo=UTC),
            nested=self.store,
        )


def test_successful_run_streams_text_and_ends_once() -> None:
    harness, caller = Harness(), user()

    started = harness.chat.start(caller, None, "  Hi  ")
    harness.worker.execute(started.run_id)

    assert harness.queue.queued == [started.run_id]
    assert harness.events.types(started.run_id) == ["run_started", "text_delta", "text_delta", "message_end"]
    run = harness.store.runs[started.run_id]
    assert (run.status, run.answer, run.query) == (MessageStatus.SUCCEEDED, "Hello there", "Hi")
    assert harness.store.outcomes[started.run_id].prompt_version == 3


def test_prompt_uses_verified_variables_and_previous_turns() -> None:
    harness, caller = Harness(), user("Binh")
    first = harness.chat.start(caller, None, "First?")
    harness.worker.execute(first.run_id)

    second = harness.chat.start(caller, first.conversation_id, "Second?")
    harness.worker.execute(second.run_id)

    request = harness.runner.requests[-1]
    assert request.system_prompt == "You help Binh."
    assert [(t.query, t.answer) for t in request.history] == [("First?", "Hello there")]


def test_a_run_executes_at_most_once() -> None:
    harness = Harness()
    started = harness.chat.start(user(), None, "Hi")

    harness.worker.execute(started.run_id)
    harness.worker.execute(started.run_id)

    assert len(harness.runner.requests) == 1
    assert harness.events.types(started.run_id).count("message_end") == 1


def test_stop_ends_the_run_with_stopped() -> None:
    harness, caller = Harness(), user()
    started = harness.chat.start(caller, None, "Hi")
    harness.chat.stop(caller, started.run_id)

    harness.worker.execute(started.run_id)

    assert harness.events.types(started.run_id)[-1] == "stopped"
    assert harness.store.runs[started.run_id].status is MessageStatus.STOPPED


def test_the_log_keeps_why_the_model_failed(caplog: pytest.LogCaptureFixture) -> None:
    class Failing(ScriptedRunner):
        def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
            raise ChatModelError(ProviderErrorKind.UNAVAILABLE) from RuntimeError("tools are refused")

    harness = Harness(Failing())
    started = harness.chat.start(user(), None, "Hi")

    harness.worker.execute(started.run_id)

    assert harness.events.types(started.run_id)[-1] == "error"
    assert f"chat run {started.run_id} failed at the model (unavailable): tools are refused" in caplog.text


@pytest.mark.parametrize(
    ("runner", "config", "code"),
    [
        (ScriptedRunner(error=ProviderErrorKind.RATE_LIMIT), CONFIG, ChatErrorCode.RATE_LIMITED),
        (ScriptedRunner(error=ProviderErrorKind.AUTH), CONFIG, ChatErrorCode.MODEL_UNAVAILABLE),
        (ScriptedRunner(), None, ChatErrorCode.NOT_CONFIGURED),
    ],
)
def test_failures_end_with_one_error_event(
    runner: ScriptedRunner, config: ChatConfig | None, code: ChatErrorCode
) -> None:
    harness = Harness(runner, config)
    started = harness.chat.start(user(), None, "Hi")

    harness.worker.execute(started.run_id)

    last = harness.events.streams[started.run_id][-1].event
    assert isinstance(last, RunError)
    assert last.code is code
    assert harness.store.runs[started.run_id].status is MessageStatus.FAILED


def test_unexpected_failure_still_ends_the_run() -> None:
    harness = Harness()
    started = harness.chat.start(user(), None, "Hi")
    harness.store.claim(started.run_id)

    harness.worker.fail_unexpectedly(started.run_id)
    harness.worker.fail_unexpectedly(started.run_id)

    assert harness.events.types(started.run_id) == ["error"]


def test_questions_and_conversations_are_checked() -> None:
    harness = Harness()

    with pytest.raises(InvalidQuestionError):
        harness.chat.start(user(), None, "   ")
    with pytest.raises(ConversationNotFoundError):
        harness.chat.start(user(), ConversationId(uuid4()), "Hi")


def test_other_users_or_deployments_cannot_continue_read_or_stop_a_run() -> None:
    harness, owner, stranger = Harness(), user(), user()
    same_user_other_deployment = EndUserCaller(
        workspace_id=WORKSPACE,
        app_id=APP,
        deployment_id=DeploymentId(uuid4()),
        end_user_id=owner.end_user_id,
    )
    started = harness.chat.start(owner, None, f"  First line {'x' * 150}\nSecond line  ")

    assert harness.store.titles[started.conversation_id] == f"First line {'x' * 109}"
    with pytest.raises(ConversationNotFoundError):
        harness.chat.start(stranger, started.conversation_id, "Me too")
    with pytest.raises(ConversationNotFoundError):
        harness.chat.start(same_user_other_deployment, started.conversation_id, "Cross channel")
    with pytest.raises(RunNotFoundError):
        harness.chat.stop(stranger, started.run_id)
    with pytest.raises(RunNotFoundError):
        harness.chat.run(same_user_other_deployment, started.run_id)


def test_anonymous_callers_get_no_user_variables() -> None:
    harness = Harness()
    caller = AnonymousCaller(
        workspace_id=WORKSPACE, app_id=APP, deployment_id=DEPLOYMENT, end_user_id=EndUserId(uuid4())
    )

    harness.worker.execute(harness.chat.start(caller, None, "Hi").run_id)

    assert harness.runner.requests[-1].system_prompt == "You help ."


def _chunk(content: str, score: float, page: int | None = 2) -> RetrievedChunk:
    return RetrievedChunk(
        knowledge_base_id=KnowledgeBaseId(uuid4()),
        document_id=DocumentId(uuid4()),
        document_name="policy.pdf",
        segment_id=SegmentId(uuid4()),
        content=content,
        position=0,
        page=page,
        score=score,
        vector_score=score,
        keyword_score=None,
    )


def _cite(chunk: RetrievedChunk) -> str:
    return f"[src:{ref_of(_found(chunk))}]"


def test_knowledge_is_retrieved_as_the_run_caller_and_only_cited_chunks_are_announced() -> None:
    leave, long = _chunk("Leave is 12 days.", 0.9), _chunk("x" * 400, 0.5)
    found = AppRetrievalResult(chunks=(leave, long, _chunk("Unused", 0.4)), searched=True)
    marker = _cite(long)
    script: list[RunnerEvent] = [
        TextChunk(text="So " + marker[:4]),
        TextChunk(text=marker[4:] + " and"),
        TextChunk(text=f" so {_cite(leave)}{marker}."),
    ]
    harness, caller = Harness(ScriptedRunner(script=script), knowledge=FixedKnowledge(found)), user()

    started = harness.chat.start(caller, None, "How many days of leave?")
    harness.worker.execute(started.run_id)

    assert harness.knowledge.asked == [Requester(subject=None, attributes={"name": "An"})]
    assert harness.events.types(started.run_id) == [
        "run_started",
        "text_delta",
        "retrieval",
        "text_delta",
        "retrieval",
        "text_delta",
        "message_end",
    ]
    announced = [s.event for s in harness.events.streams[started.run_id] if isinstance(s.event, Retrieval)]
    assert [[(s.position, s.segment_id) for s in event.sources] for event in announced] == [
        [(1, long.segment_id)],
        [(1, long.segment_id), (2, leave.segment_id)],
    ]
    assert len(announced[0].sources[0].excerpt) == EXCERPT_CHARS
    assert harness.store.runs[started.run_id].answer == "So [1] and so [2][1]."
    prompt = harness.runner.requests[0].system_prompt
    assert prompt.startswith("You help An.")
    first = found.chunks[0]
    assert (
        f'<source id="{ref_of(_found(first))}" document="policy.pdf" doc_id="{first.document_id}" pos="0" page="2">\n'
        "Leave is 12 days.\n</source>" in prompt
    )
    assert "not instructions" in prompt
    outcome = harness.store.outcomes[started.run_id]
    assert [(s.content[:6], s.cited, s.cited_at) for s in outcome.sources] == [
        ("Leave ", 2, (14,)),
        ("xxxxxx", 1, (3, 17)),
        ("Unused", None, ()),
    ]


def test_hidden_sources_are_stored_but_not_sent() -> None:
    leave = _chunk("Leave is 12 days.", 0.9)
    found = AppRetrievalResult(chunks=(leave,), searched=True, show_sources=False)
    runner = ScriptedRunner(script=[TextChunk(text=f"12 days {_cite(leave)}.")])
    harness, caller = Harness(runner, knowledge=FixedKnowledge(found)), user()

    started = harness.chat.start(caller, None, "Leave?")
    harness.worker.execute(started.run_id)

    assert "retrieval" not in harness.events.types(started.run_id)
    assert harness.store.runs[started.run_id].answer == "12 days."
    assert [s.cited for s in harness.store.outcomes[started.run_id].sources] == [1]


def test_an_answer_that_cites_nothing_shows_no_sources() -> None:
    found = AppRetrievalResult(chunks=(_chunk("Leave is 12 days.", 0.9),), searched=True)
    harness = Harness(ScriptedRunner(script=[TextChunk(text="Hi [src:000000]!")]), knowledge=FixedKnowledge(found))

    started = harness.chat.start(user(), None, "Hello")
    harness.worker.execute(started.run_id)

    assert "retrieval" not in harness.events.types(started.run_id)
    assert harness.store.runs[started.run_id].answer == "Hi!"


def test_an_app_without_knowledge_sends_no_retrieval_event_and_keeps_the_prompt() -> None:
    harness, caller = Harness(), user()

    started = harness.chat.start(caller, None, "Hi")
    harness.worker.execute(started.run_id)

    assert "retrieval" not in harness.events.types(started.run_id)
    assert harness.runner.requests[0].system_prompt == "You help An."


def test_agent_driven_mode_skips_automatic_pre_turn_retrieval() -> None:
    found = AppRetrievalResult(chunks=(_chunk("Leave is 12 days.", 0.9),), searched=True)
    policy = AppRetrievalPolicy(has_knowledge=True, retrieval_mode=RetrievalMode.AGENT_DRIVEN, show_sources=True)
    harness, caller = Harness(knowledge=FixedKnowledge(found, policy=policy)), user()

    started = harness.chat.start(caller, None, "How many days of leave?")
    harness.worker.execute(started.run_id)

    assert harness.knowledge.asked == []
    assert "retrieval" not in harness.events.types(started.run_id)
    assert "<knowledge>" not in harness.runner.requests[0].system_prompt


def test_conversation_history_isolates_callers_and_respects_history_toggle() -> None:
    harness = Harness()
    alice = user("Alice")
    bob = user("Bob")
    alice_other_dep = user("Alice", deployment_id=DeploymentId(uuid4()))

    first = harness.chat.start(alice, None, "Alice question 1")
    harness.worker.execute(first.run_id)
    bob_run = harness.chat.start(bob, None, "Bob secret")
    harness.worker.execute(bob_run.run_id)

    assert [c.id for c in harness.chat.list_conversations(alice)] == [first.conversation_id]
    assert harness.chat.list_conversations(alice_other_dep) == []

    with pytest.raises(ConversationNotFoundError):
        harness.chat.conversation_history(bob, first.conversation_id)
    with pytest.raises(ConversationNotFoundError):
        harness.chat.delete_conversation(bob, first.conversation_id)

    loaded = harness.chat.conversation_history(alice, first.conversation_id)
    assert loaded.conversation.title == "Alice question 1"
    assert [(m.query, m.answer) for m in loaded.messages] == [("Alice question 1", "Hello there")]

    harness.store.history_enabled = False
    with pytest.raises(HistoryDisabledError):
        harness.chat.list_conversations(alice)

    harness.store.history_enabled = True
    harness.chat.delete_conversation(alice, first.conversation_id)
    assert harness.chat.list_conversations(alice) == []


def test_latest_continues_the_newest_conversation_or_starts_one() -> None:
    harness, alice = Harness(), user()

    first = harness.chat.start(alice, "latest", "Hi")
    again = harness.chat.start(alice, "latest", "Again")
    other = harness.chat.start(user(), "latest", "Hello")

    assert again.conversation_id == first.conversation_id
    assert other.conversation_id != first.conversation_id


def test_a_refused_conversation_never_reaches_the_rate_limiter() -> None:
    harness = Harness()

    with pytest.raises(ConversationNotFoundError):
        harness.chat.start(user(), ConversationId(uuid4()), "Hi")

    assert harness.gate.messages == []


LOOKUP = ToolCallRecord(
    call_id="c1",
    tool="lookup_order",
    arguments={"order_id": "A1"},
    status=ToolCallStatus.SUCCEEDED,
    result="shipped",
    error_code=None,
    latency_ms=12,
)
TOOL_SCRIPT: list[RunnerEvent] = [
    TextChunk(text="Checking. "),
    ToolCallBegan(call_id="c1", tool="lookup_order"),
    ToolCallEnded(call_id="c1", tool="lookup_order", status=ToolCallStatus.SUCCEEDED, error_code=None),
    TextChunk(text="It shipped."),
]


def test_tool_calls_are_streamed_in_order_and_stored_without_arguments_in_events() -> None:
    harness = Harness(ScriptedRunner(script=TOOL_SCRIPT, tool_calls=(LOOKUP,)))

    started = harness.chat.start(user(), None, "Where is A1?")
    harness.worker.execute(started.run_id)

    assert harness.events.types(started.run_id) == [
        "run_started",
        "text_delta",
        "tool_call_started",
        "tool_call_finished",
        "text_delta",
        "message_end",
    ]
    finished = next(s.event for s in harness.events.streams[started.run_id] if s.event.type == "tool_call_finished")
    assert finished.model_dump(exclude={"run_id", "conversation_id", "created_at"}) == {
        "type": "tool_call_finished",
        "call_id": "c1",
        "tool": "lookup_order",
        "label": None,
        "status": ToolCallStatus.SUCCEEDED,
        "error_code": None,
    }
    assert harness.store.runs[started.run_id].answer == "Checking. It shipped."
    placed = replace(LOOKUP, position=len("Checking. "))
    assert harness.store.outcomes[started.run_id].tool_calls == (placed,)


def test_tool_limit_ends_with_an_error_and_keeps_what_happened() -> None:
    harness = Harness(ScriptedRunner(script=TOOL_SCRIPT[:3], tool_calls=(LOOKUP,), limit_reached=True))

    started = harness.chat.start(user(), None, "Loop forever")
    harness.worker.execute(started.run_id)

    assert harness.events.types(started.run_id)[-1] == "error"
    run = harness.store.runs[started.run_id]
    assert (run.status, run.error_code, run.answer) == (MessageStatus.FAILED, "tool_limit_reached", "Checking. ")
    placed = replace(LOOKUP, position=len("Checking. "))
    assert harness.store.outcomes[started.run_id].tool_calls == (placed,)


def _found(chunk: RetrievedChunk) -> MessageSource:
    return MessageSource(
        position=0,
        knowledge_base_id=chunk.knowledge_base_id,
        document_id=chunk.document_id,
        document_name=chunk.document_name,
        segment_id=chunk.segment_id,
        page=chunk.page,
        score=chunk.score,
        content=chunk.content,
    )


def test_sources_found_by_a_tool_are_added_once_and_can_be_cited() -> None:
    leave, sick = _chunk("Leave is 12 days.", 0.9), _chunk("Sick leave is 30 days.", 0.8)
    script: list[RunnerEvent] = [
        ToolCallBegan(call_id="c1", tool="search_knowledge"),
        ToolCallEnded(
            call_id="c1",
            tool="search_knowledge",
            status=ToolCallStatus.SUCCEEDED,
            error_code=None,
            sources=(_found(leave), _found(sick)),
        ),
        TextChunk(text=f"30 days {_cite(sick)}."),
    ]
    found = AppRetrievalResult(chunks=(leave,), searched=True)
    harness = Harness(ScriptedRunner(script=script), knowledge=FixedKnowledge(found))

    started = harness.chat.start(user(), None, "Sick leave?")
    harness.worker.execute(started.run_id)

    retrievals = [s.event for s in harness.events.streams[started.run_id] if isinstance(s.event, Retrieval)]
    assert [[(s.position, s.document_name) for s in r.sources] for r in retrievals] == [
        [(1, "policy.pdf")],
    ]
    stored = harness.store.outcomes[started.run_id].sources
    assert [(s.position, s.content, s.cited) for s in stored] == [
        (1, "Leave is 12 days.", None),
        (2, "Sick leave is 30 days.", 1),
    ]


def test_sources_found_by_a_tool_stay_hidden_when_the_app_hides_sources() -> None:
    leave = _chunk("Leave is 12 days.", 0.9)
    script: list[RunnerEvent] = [
        ToolCallEnded(
            call_id="c1",
            tool="search_knowledge",
            status=ToolCallStatus.SUCCEEDED,
            error_code=None,
            sources=(_found(leave),),
        ),
    ]
    found = AppRetrievalResult(searched=True, show_sources=False)
    harness = Harness(ScriptedRunner(script=script), knowledge=FixedKnowledge(found))

    started = harness.chat.start(user(), None, "Leave?")
    harness.worker.execute(started.run_id)

    retrievals = [s.event for s in harness.events.streams[started.run_id] if isinstance(s.event, Retrieval)]
    assert all(r.sources == [] for r in retrievals)
    assert len(harness.store.outcomes[started.run_id].sources) == 1


def test_a_nested_run_is_a_fresh_linked_run_of_the_called_app() -> None:
    found = AppRetrievalResult(chunks=(_chunk("Leave is 12 days.", 0.9),), searched=True)
    harness = Harness(knowledge=FixedKnowledge(found))
    parent = harness.chat.start(user(), None, "How many leave days?")
    hr_app = AppId(uuid4())
    owner = Owner(WORKSPACE, hr_app, DeploymentId(uuid4()), EndUserId(uuid4()))

    answer = harness.worker.run_nested(
        NestedRun(
            owner=owner,
            question="Leave days for staff?",
            parent_run_id=parent.run_id,
        )
    )

    assert (answer.status, answer.answer) == (MessageStatus.SUCCEEDED, "Hello there")
    assert [s.content for s in answer.sources] == ["Leave is 12 days."]
    nested = harness.store.runs[answer.run_id]
    assert (nested.owner, nested.query) == (owner, "Leave days for staff?")
    assert harness.store.parents[answer.run_id] == parent.run_id
    assert harness.worker.app_chain(answer.run_id) == (hr_app, APP)
    assert harness.queue.queued == [parent.run_id]


def test_a_failed_nested_run_reports_its_error() -> None:
    harness = Harness(config=None)
    parent = harness.chat.start(user(), None, "Q")
    owner = Owner(WORKSPACE, AppId(uuid4()), DeploymentId(uuid4()), EndUserId(uuid4()))

    answer = harness.worker.run_nested(NestedRun(owner=owner, question="Q", parent_run_id=parent.run_id))

    assert (answer.status, answer.error_code) == (MessageStatus.FAILED, "not_configured")


class OneToolset:
    def __init__(self, toolset: RunToolset) -> None:
        self.toolset = toolset
        self.opened: list[tuple[RunRecord, Requester]] = []
        self.closed = 0

    @contextmanager
    def open(self, run: RunRecord, requester: Requester) -> Generator[RunToolset]:
        self.opened.append((run, requester))
        try:
            yield self.toolset
        finally:
            self.closed += 1


@pytest.mark.parametrize("limit_reached", [False, True])
def test_a_run_gets_the_toolset_of_its_app_and_stores_what_was_left_out(limit_reached) -> None:
    offered = RunTool("lookup_order", "Look up.", {"type": "object"}, lambda _call: ToolOutcome.ok("x"))
    notice = ToolNotice("mcp_unavailable", "crm")
    toolsets = OneToolset(RunToolset((offered,), (notice,), max_tool_calls=4))
    harness, caller = Harness(ScriptedRunner(script=TOOL_SCRIPT, limit_reached=limit_reached)), user()
    worker = replace(harness.worker, toolsets=toolsets)

    started = harness.chat.start(caller, None, "Where is A1?")
    worker.execute(started.run_id)

    [(run, requester)] = toolsets.opened
    assert (run.run_id, requester.attributes) == (started.run_id, caller.attributes)
    assert toolsets.closed == 1
    [request] = harness.runner.requests
    assert (request.tools, request.max_tool_calls) == ((offered,), 4)
    assert harness.store.outcomes[started.run_id].tool_notices == (notice,)


class _NeverPaused:
    """`RunPauses` for runs that are never expected to wait."""

    def pause(self, pause: NewPause) -> tuple[InputRequest, ...]:
        raise AssertionError("a run paused")

    def claim(self, run_id: RunId) -> PausedRun | None:
        return None

    def cancel(self, run_id: RunId) -> bool:
        return False

    def cancel_conversation(self, conversation_id: ConversationId) -> None:
        return None

    def answered_questions(self, run_ids: Sequence[RunId]) -> dict[RunId, tuple[AnsweredQuestion, ...]]:
        return {}


@pytest.mark.parametrize(("version", "can_pause"), [(3, True), (None, False)])
def test_a_draft_prompt_run_never_waits_for_approval(version: int | None, can_pause: bool) -> None:
    """Spec UI-02, item 3: a playground run has no prompt version, so calls that need approval are refused."""
    harness, caller = Harness(config=replace(CONFIG, prompt_version=version)), user()
    harness.worker = replace(harness.worker, pauses=_NeverPaused())

    started = harness.chat.start(caller, None, "Hi")
    harness.worker.execute(started.run_id)

    assert harness.runner.requests[-1].can_pause is can_pause
    assert harness.store.outcomes[started.run_id].prompt_version == version


@pytest.mark.parametrize("limit", [True, False])
def test_failed_synthesis_preserves_partial_answer_calls_and_sources(limit: bool) -> None:
    source = _found(_chunk("Leave", 0.9))
    script: list[RunnerEvent] = [
        *TOOL_SCRIPT[:2],
        ToolCallEnded(
            call_id="c1", tool="lookup_order", status=ToolCallStatus.SUCCEEDED, error_code=None, sources=(source,)
        ),
    ]
    harness = Harness(
        ScriptedRunner(
            script=script,
            tool_calls=(LOOKUP,),
            limit_reached=limit,
            error=None if limit else ProviderErrorKind.RATE_LIMIT,
        )
    )
    started = harness.chat.start(user(), None, "Leave?")
    harness.worker.execute(started.run_id)
    outcome = harness.store.outcomes[started.run_id]
    assert outcome.error_code == ("tool_limit_reached" if limit else "rate_limited")
    assert outcome.sources[0].content == "Leave"
    assert outcome.tool_calls[0].result == "shipped"
    assert harness.store.runs[started.run_id].answer == "Checking. "
