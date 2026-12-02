"""Chat use cases.

`ChatService` runs in the API: it starts runs, reads their events, and stops them.
`ChatRunService` runs in a worker: it executes one run and publishes its events.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from domain.prompts.template import render_prompt
from enums.chat import ChatErrorCode, MessageStatus
from libs.caller import EndUserCaller, WidgetCaller
from services.chat.contracts import (
    ERROR_MAP,
    ChatConfigSource,
    ChatModelError,
    ChatModelRunner,
    ChatNotConfiguredError,
    ConversationId,
    ConversationNotFoundError,
    ConversationStore,
    InvalidQuestionError,
    ModelCredentials,
    ModelRequest,
    Owner,
    RunEventStream,
    RunId,
    RunOutcome,
    RunQueue,
    RunRecord,
    RunStore,
    StartedRun,
    StopFlags,
    StoredEvent,
)
from services.chat.events import MessageEnd, RunError, RunEvent, RunStarted, Stopped, TextDelta, Usage

MAX_QUESTION_LENGTH = 8000
HISTORY_TURNS = 10


def owner_of(caller: WidgetCaller) -> Owner:
    return Owner(workspace_id=caller.workspace_id, app_id=caller.app_id, end_user_id=caller.end_user_id)


def prompt_variables(caller: WidgetCaller) -> dict[str, str]:
    """Verified values a prompt template may use, as `user.<name>` and `user.role`."""
    attributes = caller.attributes if isinstance(caller, EndUserCaller) else {}
    return {f"user.{name}": value for name, value in attributes.items()} | {"user.role": caller.role}


@dataclass(frozen=True, slots=True)
class ChatService:
    """Invariant: an end user reads and stops only runs of their own conversations (owner chain on every call)."""

    conversations: ConversationStore
    events: RunEventStream
    stop_flags: StopFlags
    queue: RunQueue

    def start(self, caller: WidgetCaller, conversation_id: ConversationId | None, question: str) -> StartedRun:
        """Create the run and queue it. Raises `InvalidQuestionError` or `ConversationNotFoundError`."""
        text = question.strip()
        if not text or len(text) > MAX_QUESTION_LENGTH:
            raise InvalidQuestionError
        owner = owner_of(caller)
        if conversation_id is None:
            conversation_id = self.conversations.start_conversation(owner, caller.role)
        elif not self.conversations.conversation_exists(owner, conversation_id):
            raise ConversationNotFoundError
        run_id = self.conversations.create_run(owner, conversation_id, caller.role, text, prompt_variables(caller))
        read_from = self.events.position(run_id)
        self.queue.enqueue(run_id)
        return StartedRun(run_id=run_id, conversation_id=conversation_id, read_from=read_from)

    def run(self, caller: WidgetCaller, run_id: RunId) -> RunRecord:
        """The run, if it belongs to the caller. Raises `RunNotFoundError`."""
        return self.conversations.get_run(owner_of(caller), run_id)

    def read(self, run_id: RunId, after: str, block_ms: int) -> list[StoredEvent]:
        """Events after `after`. Call `run()` first: this does not check ownership on every poll."""
        return self.events.read(run_id, after, block_ms)

    def stop(self, caller: WidgetCaller, run_id: RunId) -> None:
        self.conversations.get_run(owner_of(caller), run_id)
        self.stop_flags.request_stop(run_id)


@dataclass(frozen=True, slots=True)
class ChatRunService:
    """Executes one run.

    Invariants:
    - A run executes at most once: the worker must claim it (PENDING → RUNNING) first.
    - Every claimed run ends with exactly one terminal event and a terminal status, even on failure.
    - The message row is written before the terminal event is published.
    """

    runs: RunStore
    configs: ChatConfigSource
    credentials: ModelCredentials
    model: ChatModelRunner
    events: RunEventStream
    stop_flags: StopFlags
    clock: Callable[[], datetime]

    def execute(self, run_id: RunId) -> None:
        run = self.runs.load(run_id)
        if run is None or not self.runs.claim(run_id):
            return
        started = time.monotonic()
        self.events.publish(run.run_id, RunStarted(**self._meta(run)))
        try:
            self._answer(run, started)
        except ChatNotConfiguredError:
            self._fail(run, started, ChatErrorCode.NOT_CONFIGURED, 503, ChatNotConfiguredError.message)
        except ChatModelError as error:
            code, status, message = ERROR_MAP[error.kind]
            self._fail(run, started, code, status, message)

    def fail_unexpectedly(self, run_id: RunId) -> None:
        """Called by the task adapter when `execute` raised an unexpected error: end the run as failed.

        No-op when the run already ended, so the one-terminal-event invariant holds.
        """
        run = self.runs.load(run_id)
        if run is None or run.status is not MessageStatus.RUNNING:
            return
        self._fail(run, time.monotonic(), ChatErrorCode.INTERNAL_ERROR, 500, "Something went wrong. Try again.")

    def _answer(self, run: RunRecord, started: float) -> None:
        config = self.configs.resolve(run.owner.workspace_id, run.owner.app_id, run.role)
        request = ModelRequest(
            provider=config.provider,
            model=config.model,
            credentials=self.credentials.get(run.owner.workspace_id, config.provider),
            system_prompt=render_prompt(config.prompt_template, run.variables),
            history=self.runs.history(run, HISTORY_TURNS),
            question=run.query,
        )
        chunks: list[str] = []

        def on_delta(text: str) -> bool:
            chunks.append(text)
            self.events.publish(run.run_id, TextDelta(**self._meta(run), text=text))
            return not self.stop_flags.is_stop_requested(run.run_id)

        result = self.model.stream(request, on_delta)
        outcome = RunOutcome(
            usage=result.usage,
            latency_ms=_elapsed_ms(started),
            provider=config.provider,
            model=config.model,
            prompt_version=config.prompt_version,
        )
        status = MessageStatus.SUCCEEDED if result.completed else MessageStatus.STOPPED
        self.runs.finish(run.run_id, status, "".join(chunks), outcome)
        end: RunEvent = (
            MessageEnd(**self._meta(run), usage=result.usage, latency_ms=outcome.latency_ms)
            if result.completed
            else Stopped(**self._meta(run))
        )
        self.events.publish(run.run_id, end)

    def _fail(self, run: RunRecord, started: float, code: ChatErrorCode, status: int, message: str) -> None:
        outcome = RunOutcome(usage=Usage(), latency_ms=_elapsed_ms(started), error_code=code.value)
        self.runs.finish(run.run_id, MessageStatus.FAILED, "", outcome)
        self.events.publish(run.run_id, RunError(**self._meta(run), code=code, status=status, message=message))

    def _meta(self, run: RunRecord) -> dict[str, Any]:
        return {"run_id": run.run_id, "conversation_id": run.conversation_id, "created_at": self.clock()}


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
