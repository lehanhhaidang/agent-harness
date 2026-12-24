"""Chat messages answered by a workflow instead of a model (spec W10-10).

A bot of a workflow belongs to a hidden agent of that workflow, so a message arrives, waits, and is answered like any
chat run. Its worker does not wait: it starts the workflow's run, and the end of that run ends the chat run.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID, uuid5

from domain.workflows.chat import message_of
from enums.chat import TERMINAL_STATUSES, ChatErrorCode, MessageStatus
from enums.workflows import OnBusy
from libs.caller import DeploymentId, WorkspaceId
from services.channels.chat import EXPIRED_BUTTON_REPLY
from services.channels.contracts import PRESSED_ON, PRESSED_VALUE
from services.channels.settings import ChannelDeploymentStore, may_write
from services.chat.contracts import ConversationId, RunEventStream, RunId, RunOutcome, RunQueue, RunRecord, RunStore
from services.chat.events import MessageEnd, RunError, RunStarted, Stopped, TextDelta, Usage
from services.chat.posts import PostStore
from services.workflows.contracts import WorkflowId, WorkflowsError
from services.workflows.questions import ChatAnswer, ChatQuestions
from services.workflows.reports import Report
from services.workflows.run_contracts import NO_CALLER, ChatStart, ReplyTarget, TooManyRunsError, WorkflowRunId
from services.workflows.runs import WorkflowRunService

MANAGED_WORKFLOW_CHAT = "workflow_chat"
BUSY_REPLY = "Still working on your earlier message. Please wait for its answer."
UNAVAILABLE_REPLY = "This bot is not available right now."


@dataclass(frozen=True, slots=True)
class Place:
    """Where a conversation is and whose it is."""

    deployment_id: DeploymentId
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
        return self.subject.partition(":")[2] if self.channel else self.subject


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
    clock: Callable[[], datetime]

    def finish(self, chat_run_id: UUID, text: str, *, succeeded: bool) -> None:
        """Safe to repeat. Also starts the conversation's next message. A failure without a text says nothing."""
        run = self.runs.load(RunId(chat_run_id))
        if run is None:
            return
        if run.status not in TERMINAL_STATUSES:
            self._end(run, text, succeeded=succeeded)
        self.deliver(run.run_id)
        if following := self.store.following(run.run_id):
            self.queue.enqueue(following)

    def _end(self, run: RunRecord, text: str, *, succeeded: bool) -> None:
        if not (succeeded or text):
            self.runs.finish(run.run_id, MessageStatus.STOPPED, "", RunOutcome(usage=Usage(), latency_ms=0))
            self.events.publish(run.run_id, Stopped(**self.meta(run)))
            return
        status = MessageStatus.SUCCEEDED if succeeded else MessageStatus.FAILED
        code = None if succeeded else ChatErrorCode.INTERNAL_ERROR
        outcome = RunOutcome(usage=Usage(), latency_ms=0, error_code=code)
        self.runs.finish(run.run_id, status, text if succeeded else "", outcome)
        if not succeeded:
            event = RunError(**self.meta(run), code=ChatErrorCode.INTERNAL_ERROR, status=500, message=text)
            self.events.publish(run.run_id, event)
            return
        if text:
            self.events.publish(run.run_id, TextDelta(**self.meta(run), text=text))
        self.events.publish(run.run_id, MessageEnd(**self.meta(run), usage=Usage(), latency_ms=0))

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

    def _start(self, workflow_id: WorkflowId, message: RunRecord) -> None:
        trigger = self.runs.chat_trigger(message.owner.workspace_id, workflow_id)
        if trigger is None:
            self._refuse(message, UNAVAILABLE_REPLY)
            return
        ahead = self.store.ahead(message.run_id) if message.status is MessageStatus.PENDING else 0
        if ahead and trigger.on_busy is not OnBusy.PARALLEL:
            if trigger.on_busy is OnBusy.SKIP or ahead > trigger.queue_limit:
                self._refuse(message, BUSY_REPLY)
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
            self._refuse(message, BUSY_REPLY)
        except WorkflowsError:
            self._refuse(message, UNAVAILABLE_REPLY)

    def _answered(self, message: RunRecord) -> bool:
        """Whether the message was for a question. A button only answers the question it came with."""
        pressed, on_message = message.variables.get(PRESSED_VALUE), message.variables.get(PRESSED_ON)
        if pressed is not None and on_message is None:
            return False
        given = ChatAnswer(message.run_id, message.conversation_id, message.query, pressed, on_message)
        if self.questions.answer(given):
            self._begin(message)
            self.answers.finish(message.run_id, "", succeeded=True)
            return True
        if on_message is not None:  # answered in another way since it was pressed
            self._refuse(message, EXPIRED_BUTTON_REPLY)
        return on_message is not None

    def _begin(self, message: RunRecord) -> None:
        if self.answers.runs.claim(message.run_id):
            self.answers.events.publish(message.run_id, RunStarted(**self.answers.meta(message)))

    def _refuse(self, message: RunRecord, text: str) -> None:
        self._begin(message)
        self.answers.finish(message.run_id, text, succeeded=False)

    def _message(self, message: RunRecord, history: int) -> Mapping[str, Any]:
        place = self.store.place(message.owner.workspace_id, message.conversation_id)
        attributes = _attributes(message)
        sender = {
            "id": place.sender_id if place else None,
            "name": attributes.get("name"),
            "username": attributes.get("username"),
            "verified": False,
        }
        return message_of(
            message.query,
            channel=place.channel if place else None,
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

    def target(self, workspace_id: WorkspaceId, conversation_id: UUID) -> ReplyTarget | None:
        place = self.store.place(workspace_id, conversation_id)
        if place is None or place.channel is None:
            return ReplyTarget(None, "") if place else None
        bot = self.deployments.get_target(place.deployment_id)
        if bot is None or not bot.enabled or not may_write(bot, place.sender_id):
            return None
        return ReplyTarget(bot.connection_id, place.chat[1])

    def keep(self, workspace_id: WorkspaceId, conversation_id: UUID, message_id: UUID, text: str) -> None:
        self.posts.post(workspace_id, ConversationId(conversation_id), RunId(message_id), text)


def _attributes(message: RunRecord) -> dict[str, str]:
    return {k.removeprefix("user."): v for k, v in message.variables.items() if k.startswith("user.")}
