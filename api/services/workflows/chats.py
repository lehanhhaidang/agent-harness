"""Chat messages answered by a workflow instead of a model (spec W10-10).

A bot of a workflow belongs to a hidden agent of that workflow, so a message arrives, waits, and is answered like any
chat run. Its worker does not wait: it starts the workflow's run, and the end of that run ends the chat run.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID, uuid5

from domain.workflows.chat import message_of
from enums.chat import TERMINAL_STATUSES, ChatErrorCode, MessageStatus
from enums.deployments import DeploymentKind
from enums.workflows import OnBusy
from libs.caller import DeploymentId, WorkspaceId
from services.channels.chat import EXPIRED_BUTTON_REPLY
from services.channels.contracts import PRESSED_ON, PRESSED_VALUE
from services.channels.settings import ChannelDeploymentStore, may_write
from services.chat.contracts import ConversationId, RunEventStream, RunId, RunOutcome, RunQueue, RunRecord, RunStore
from services.chat.events import MessageEnd, RunError, RunEvent, RunStarted, Stopped, TextDelta, Usage
from services.chat.posts import PostStore
from services.workflows.contracts import WorkflowId, WorkflowsError
from services.workflows.questions import ChatAnswer, ChatQuestions
from services.workflows.reports import Report
from services.workflows.run_contracts import (
    NO_CALLER,
    ChatStart,
    ReplyTarget,
    TooManyRunsError,
    WorkflowRunId,
    WorkflowRunStore,
)
from services.workflows.runs import WorkflowRunService

MANAGED_WORKFLOW_CHAT = "workflow_chat"
BUSY_REPLY = "Still working on your earlier message. Please wait for its answer."
UNAVAILABLE_REPLY = "This bot is not available right now."
ERROR_STATUS = {
    ChatErrorCode.WORKFLOW_FAILED: 500,
    ChatErrorCode.RATE_LIMITED: 429,
    ChatErrorCode.NOT_CONFIGURED: 503,
    ChatErrorCode.INVALID_REQUEST: 400,
}
"""How `/v1` answers each failure."""


@dataclass(frozen=True, slots=True)
class Place:
    """Where a conversation is and whose it is."""

    deployment_id: DeploymentId
    kind: DeploymentKind
    enabled: bool
    channel: str | None
    """The chat app; None outside chat apps."""
    scope: str | None
    """Such as `private:42`; None outside chat apps."""
    subject: str
    """Such as `telegram:42`."""

    @property
    def chat(self) -> tuple[str | None, str]:
        """The kind of chat and its id on the platform."""
        kind, _, chat_id = (self.scope or "").partition(":")
        return kind or None, chat_id

    @property
    def sender_id(self) -> str:
        """In a chat app."""
        return self.subject.partition(":")[2]


class WorkflowChatStore(Protocol):
    def workflow_of(self, run_id: RunId) -> WorkflowId | None:
        """The workflow whose bot got the message; None for a message to an agent."""
        ...

    def ahead(self, run_id: RunId) -> int:
        """Earlier messages of the same conversation that are not done."""
        ...

    def following(self, run_id: RunId) -> RunId | None:
        """The oldest message of the conversation that is not done, when it waits to be started."""
        ...

    def append(self, run_id: RunId, text: str) -> str | None:
        """Add a paragraph to the answer of a running message; returns what was added, or None when it ended."""
        ...

    def place(self, workspace_id: WorkspaceId, conversation_id: UUID) -> Place | None:
        """None when the conversation is gone."""
        ...


@dataclass(frozen=True, slots=True)
class ChatAnswers:
    """Ends the chat run of a message once its workflow run ended."""

    store: WorkflowChatStore
    runs: RunStore
    events: RunEventStream
    queue: RunQueue
    deliver: Callable[[RunId], None]
    """Queues sending what the chat run ended with to the chat app. Repeats are sent once."""
    stopped: Callable[[RunId], bool]
    """Whether the person asked to stop the message."""
    clock: Callable[[], datetime]

    def finish(self, chat_run_id: UUID, text: str, *, succeeded: bool) -> None:
        """Safe to repeat. Also starts the conversation's next message. A failure without a text says nothing."""
        self.end(chat_run_id, text, None if succeeded else ChatErrorCode.WORKFLOW_FAILED)

    def end(self, chat_run_id: UUID, text: str, error: ChatErrorCode | None) -> None:
        run = self.runs.load(RunId(chat_run_id))
        if run is None:
            return
        if run.status not in TERMINAL_STATUSES:
            if error is not None and (not text or self.stopped(run.run_id)):
                self._close(run, MessageStatus.STOPPED, None, Stopped(**self.meta(run)))
            elif error is None or error is ChatErrorCode.WORKFLOW_FAILED:
                self._answer(run, text, error)
            else:
                self._close(run, MessageStatus.FAILED, error, self._error(run, error, text))
        self.deliver(run.run_id)
        if following := self.store.following(run.run_id):
            self.queue.enqueue(following)

    def say(self, chat_run_id: UUID, text: str) -> bool:
        """Add to the answer of a message that is still being answered. False when it is not."""
        run = self.runs.load(RunId(chat_run_id))
        added = self.store.append(RunId(chat_run_id), text) if run else None
        if run is not None and added is not None:
            self.events.publish(run.run_id, TextDelta(**self.meta(run), text=added))
        return added is not None

    def _answer(self, run: RunRecord, text: str, error: ChatErrorCode | None) -> None:
        """The rest of the answer. What the person is told about a failure belongs to it."""
        if text:
            self.say(run.run_id, text)
        if error is None:
            end = MessageEnd(**self.meta(run), usage=Usage(), latency_ms=0)
            self._close(run, MessageStatus.SUCCEEDED, None, end)
        else:
            self._close(run, MessageStatus.FAILED, error, self._error(run, error, text))

    def _error(self, run: RunRecord, code: ChatErrorCode, text: str) -> RunError:
        return RunError(**self.meta(run), code=code, status=ERROR_STATUS[code], message=text)

    def _close(self, run: RunRecord, status: MessageStatus, error: ChatErrorCode | None, event: RunEvent) -> None:
        said = self.runs.load(run.run_id)
        outcome = RunOutcome(usage=Usage(), latency_ms=0, error_code=error)
        self.runs.finish(run.run_id, status, said.answer if said else "", outcome)
        self.events.publish(run.run_id, event)

    def meta(self, run: RunRecord) -> dict[str, Any]:
        return {"run_id": run.run_id, "conversation_id": run.conversation_id, "created_at": self.clock()}


@dataclass(frozen=True, slots=True)
class WorkflowChatService:
    store: WorkflowChatStore
    runs: WorkflowRunService
    answers: ChatAnswers
    questions: ChatQuestions

    def take(self, run_id: RunId) -> bool:
        """Give a message to the question it answers, start the workflow it is for, leave it waiting, or refuse it.
        False when it is a message to an agent. Safe to repeat."""
        message = self.answers.runs.load(run_id)
        if message is None:
            return False
        if message.status not in TERMINAL_STATUSES and self._answered(message):
            return True
        workflow_id = self.store.workflow_of(run_id)
        if workflow_id is not None and message.status not in TERMINAL_STATUSES:
            self._start(workflow_id, message)
        return workflow_id is not None

    def stop(self, run_id: RunId) -> None:
        """The person stopped a message: stop the workflow that answers it, or take it out of the queue."""
        if self.store.workflow_of(run_id) is not None and not self.runs.stop_for_chat(run_id):
            self.answers.queue.enqueue(run_id)

    def _start(self, workflow_id: WorkflowId, message: RunRecord) -> None:
        if self.answers.stopped(message.run_id):
            self._refuse(message, "", ChatErrorCode.WORKFLOW_FAILED)
            return
        trigger = self.runs.chat_trigger(message.owner.workspace_id, workflow_id)
        if trigger is None:
            self._refuse(message, UNAVAILABLE_REPLY, ChatErrorCode.NOT_CONFIGURED)
            return
        ahead = 0
        if message.status is MessageStatus.PENDING and trigger.on_busy is not OnBusy.PARALLEL:
            # Outside chat apps the message a question answered is done, but its workflow is not.
            ahead = self.store.ahead(message.run_id) or int(self.questions.is_open(message.conversation_id))
        if ahead:
            if trigger.on_busy is OnBusy.SKIP or ahead > trigger.queue_limit:
                self._refuse(message, BUSY_REPLY, ChatErrorCode.RATE_LIMITED)
            return  # otherwise the end of the one before it starts it
        self._begin(message)
        report = Report(message.conversation_id, failed_text=trigger.failed_text, chat_run_id=message.run_id)
        start = ChatStart(
            workspace_id=message.owner.workspace_id,
            workflow_id=workflow_id,
            reserved_id=WorkflowRunId(uuid5(workflow_id, str(message.run_id))),
            message=self._message(message, trigger.history),
            caller={**NO_CALLER, "attributes": _attributes(message)},
            report=report,
        )
        try:
            self.runs.start_for_chat(start)
        except TooManyRunsError:
            self._refuse(message, BUSY_REPLY, ChatErrorCode.RATE_LIMITED)
        except WorkflowsError:
            self._refuse(message, UNAVAILABLE_REPLY, ChatErrorCode.NOT_CONFIGURED)

    def _answered(self, message: RunRecord) -> bool:
        """Whether the message was for a question. A button only answers the question it came with."""
        pressed, on_message = message.variables.get(PRESSED_VALUE), message.variables.get(PRESSED_ON)
        if pressed is not None and on_message is None:
            return False
        given = ChatAnswer(message.run_id, message.conversation_id, message.query, pressed, on_message)
        if answered := self.questions.answer(given):
            self._begin(message)
            carries = self.runs.answer_with(WorkflowRunId(answered.run_id), message.run_id)
            self.questions.continue_after(answered.question)
            if not carries:
                self.answers.finish(message.run_id, "", succeeded=True)
            return True
        if on_message is not None:  # answered in another way since it was pressed
            self._refuse(message, EXPIRED_BUTTON_REPLY, ChatErrorCode.INVALID_REQUEST)
        return on_message is not None

    def _begin(self, message: RunRecord) -> None:
        if self.answers.runs.claim(message.run_id):
            self.answers.events.publish(message.run_id, RunStarted(**self.answers.meta(message)))

    def _refuse(self, message: RunRecord, text: str, code: ChatErrorCode) -> None:
        self._begin(message)
        self.answers.end(message.run_id, text, code)

    def _message(self, message: RunRecord, history: int) -> Mapping[str, Any]:
        place = self.store.place(message.owner.workspace_id, message.conversation_id)
        attributes = _attributes(message)
        in_app = place is not None and place.channel is not None
        # Outside chat apps the id is one that the owner's own system vouched for.
        sender_id = place.sender_id if place and in_app else attributes.get("id")
        sender = {
            "id": sender_id,
            "name": attributes.get("name"),
            "username": attributes.get("username"),
            "verified": sender_id is not None and not in_app,
        }
        return message_of(
            message.query,
            channel=(place.channel or place.kind.value) if place else None,
            chat_kind=place.chat[0] if place else None,
            conversation_id=str(message.conversation_id),
            message_id=str(message.run_id),
            sender=sender,
            button=message.variables.get(PRESSED_VALUE),
            history=self._history(message, history),
        )

    def _history(self, message: RunRecord, wanted: int) -> list[dict[str, str]]:
        if not wanted:
            return []
        said = [
            {"role": role, "text": text}
            for turn in self.answers.runs.history(message, wanted)
            for role, text in (("user", turn.query), ("assistant", turn.answer))
            if text
        ]
        return said[-wanted:]


@dataclass(frozen=True, slots=True)
class ChatReplies:
    """Implements `WorkflowChats`: where a Reply step's message goes."""

    store: WorkflowChatStore
    deployments: ChannelDeploymentStore
    posts: PostStore
    answers: ChatAnswers
    workflow_runs: WorkflowRunStore

    def target(self, workspace_id: WorkspaceId, conversation_id: UUID) -> ReplyTarget | None:
        place = self.store.place(workspace_id, conversation_id)
        if place is None or not place.enabled:
            return None
        if place.channel is None:
            return ReplyTarget(None, "")
        bot = self.deployments.get_target(place.deployment_id)
        if bot is None or not may_write(bot, place.sender_id):
            return None
        return ReplyTarget(bot.connection_id, place.chat[1])

    def keep(self, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        self.posts.post(workspace_id, ConversationId(conversation_id), RunId(message_id), text)

    def say(self, run_id: UUID, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        found = self.workflow_runs.answering(WorkflowRunId(run_id))
        chat_run = found[1].chat_run_id if found and not found[1].asked else None
        if chat_run is None or not self.answers.say(chat_run, text):
            self.keep(workspace_id, conversation_id, message_id, text)

    def asked(self, run_id: UUID) -> None:
        found = self.workflow_runs.answering(WorkflowRunId(run_id))
        if found is None or found[1].asked or found[1].chat_run_id is None:
            return
        self.workflow_runs.set_report(found[0], replace(found[1], asked=True))
        self.answers.finish(found[1].chat_run_id, "", succeeded=True)


def _attributes(message: RunRecord) -> dict[str, str]:
    return {k.removeprefix("user."): v for k, v in message.variables.items() if k.startswith("user.")}
