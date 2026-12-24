"""Questions a workflow asks the person chatting (spec W10-11): which are open, and who ends them."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from libs.caller import AppId, DeploymentId
from services.chat.contracts import ConversationId, RunId


@dataclass(frozen=True, slots=True)
class ChatAnswer:
    """A message that may answer a question."""

    run_id: RunId
    conversation_id: ConversationId
    text: str
    button: str | None = None
    """The value of the pressed button."""
    on_message: str | None = None
    """The platform's id of the message the button is on. Only the question of that message is answered."""

    @property
    def content(self) -> dict[str, Any]:
        return {"answer": self.text, "button": self.button}


class ChatQuestionStore(Protocol):
    def answer(self, given: ChatAnswer) -> UUID | None:
        """Give the message to the oldest open question asked before it was written; returns the question, or None
        when there is none. Repeating it returns the same question."""
        ...

    def asked_on(self, deployment_id: DeploymentId, subject: str, message_id: str) -> ConversationId | None:
        """The conversation of the open question this person was asked with that message."""
        ...

    def cancel(self, deployment_id: DeploymentId, subject: str, scope: str) -> list[UUID]:
        """End every open question of a person in one chat; returns them."""
        ...

    def starts_workflow(self, app_id: AppId) -> bool:
        """Whether messages to the app start a workflow."""
        ...


@dataclass(frozen=True, slots=True)
class ChatQuestions:
    """Implements `WorkflowQuestions` of the channels."""

    store: ChatQuestionStore
    continue_after: Callable[[UUID], None]
    """Queue the run whose step waits on a question."""

    def answer(self, given: ChatAnswer) -> bool:
        question = self.store.answer(given)
        if question is not None:
            self.continue_after(question)
        return question is not None

    def asked_on(self, deployment_id: DeploymentId, subject: str, message_id: str) -> ConversationId | None:
        return self.store.asked_on(deployment_id, subject, message_id)

    def starts_workflow(self, app_id: AppId) -> bool:
        return self.store.starts_workflow(app_id)

    def cancel(self, deployment_id: DeploymentId, subject: str, scope: str) -> None:
        for question in self.store.cancel(deployment_id, subject, scope):
            self.continue_after(question)
