"""SQL implementation of `ChatQuestionStore` (spec W10-11): `workflow_requests` with a conversation."""

from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, sessionmaker

from enums.workflows import WorkflowRequestStatus, WorkflowRunStatus
from libs.caller import AppId, DeploymentId
from libs.clock import utcnow
from models import App, Conversation, EndUser, Message, WorkflowRequest, WorkflowRun
from services.chat.contracts import ConversationId
from services.workflows.chats import MANAGED_WORKFLOW_CHAT
from services.workflows.questions import Answered, ChatAnswer

ENDED = (WorkflowRunStatus.SUCCEEDED, WorkflowRunStatus.FAILED, WorkflowRunStatus.STOPPED, WorkflowRunStatus.SKIPPED)


class SqlChatQuestions:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def answer(self, given: ChatAnswer) -> Answered | None:
        by = f"chat:{given.run_id}"
        in_conversation = WorkflowRequest.conversation_id == given.conversation_id
        with self._sessions.begin() as session:
            before = select(WorkflowRequest.id, WorkflowRequest.run_id).where(
                in_conversation, WorkflowRequest.decided_by == by
            )
            answered = session.execute(before).first()
            if answered is not None:
                return Answered(*answered)
            written = select(Message.created_at).where(Message.id == given.run_id).scalar_subquery()
            earlier = _open().where(in_conversation, WorkflowRequest.created_at <= written)
            open_ones = session.scalars(earlier.with_for_update(of=WorkflowRequest)).all()
            asked = [q for q in open_ones if given.on_message is None or given.on_message in _messages(q)]
            if not asked:
                return None
            question = asked[0]
            question.status = WorkflowRequestStatus.ANSWERED
            question.answer = given.content
            question.decided_by, question.decided_at = by, utcnow()
            return Answered(question.id, question.run_id)

    def is_open(self, conversation_id: UUID) -> bool:
        statement = _open().where(WorkflowRequest.conversation_id == conversation_id).limit(1)
        with self._sessions() as session:
            return session.scalar(statement) is not None

    def asked_on(self, deployment_id: DeploymentId, subject: str, message_id: str) -> ConversationId | None:
        with self._sessions() as session:
            for question in session.scalars(_of_person(deployment_id, subject)):
                if question.conversation_id and message_id in _messages(question):
                    return ConversationId(question.conversation_id)
        return None

    def cancel(self, deployment_id: DeploymentId, subject: str, scope: str) -> list[UUID]:
        statement = _of_person(deployment_id, subject).where(Conversation.scope == scope)
        with self._sessions.begin() as session:
            questions = session.scalars(statement.with_for_update(of=WorkflowRequest)).all()
            for question in questions:
                question.status = WorkflowRequestStatus.CANCELLED
                question.decided_by, question.decided_at = "new_conversation", utcnow()
            return [question.id for question in questions]

    def starts_workflow(self, app_id: AppId) -> bool:
        with self._sessions() as session:
            return session.scalar(select(App.managed).where(App.id == app_id)) == MANAGED_WORKFLOW_CHAT


def _open() -> Select[WorkflowRequest]:
    """Questions that still take an answer, oldest first."""
    return (
        select(WorkflowRequest)
        .join(WorkflowRun, WorkflowRun.id == WorkflowRequest.run_id)
        .where(
            WorkflowRequest.conversation_id.is_not(None),
            WorkflowRequest.status == WorkflowRequestStatus.PENDING,
            WorkflowRequest.expires_at > utcnow(),
            WorkflowRun.status.not_in(ENDED),
            WorkflowRun.stop_requested.is_(False),
        )
        .order_by(WorkflowRequest.created_at, WorkflowRequest.id)
    )


def _of_person(deployment_id: DeploymentId, subject: str) -> Select[WorkflowRequest]:
    return (
        _open()
        .join(Conversation, Conversation.id == WorkflowRequest.conversation_id)
        .join(EndUser, EndUser.id == Conversation.end_user_id)
        .where(Conversation.deployment_id == deployment_id, EndUser.subject == subject)
    )


def _messages(question: WorkflowRequest) -> list[str]:
    return [str(message) for message in question.details.get("message_ids", [])]
