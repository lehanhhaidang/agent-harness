"""SQL implementation of `ConversationLogStore`."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Row, Select, case, exists, func, or_, select, tuple_
from sqlalchemy.orm import Session, sessionmaker

from enums.chat import MessageStatus
from enums.deployments import HIDDEN_DEPLOYMENT_KINDS
from libs.caller import AppId, DeploymentId, WorkspaceId
from models import App, Conversation, Deployment, EndUser, Message, MessageAttachment, UploadedFile
from repositories.chat.chat_repository import run_record
from services.apps.contracts import AppNotFoundError
from services.chat.contracts import ConversationId, ConversationNotFoundError, RunId
from services.chat.logs import ConversationFilter, ConversationLog, ConversationRow, LoggedMessage

type _Found = Row[Conversation, Deployment, EndUser]


class SqlConversationLogStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def search(
        self, workspace_id: WorkspaceId, app_id: AppId, wanted: ConversationFilter, limit: int
    ) -> tuple[ConversationRow, ...]:
        order = (Conversation.updated_at, Conversation.id)
        statement = (
            _visible(workspace_id, app_id)
            .where(*_conditions(wanted))
            .order_by(*(column.desc() for column in order))
            .limit(limit)
        )
        if wanted.before is not None:
            last = select(*order).where(
                Conversation.workspace_id == workspace_id,
                Conversation.app_id == app_id,
                Conversation.id == wanted.before,
            )
            statement = statement.where(tuple_(*order) < last.scalar_subquery())
        with self._sessions() as session:
            _require_app(session, workspace_id, app_id)
            return _rows(session, workspace_id, session.execute(statement).all())

    def read(self, workspace_id: WorkspaceId, app_id: AppId, conversation_id: ConversationId) -> ConversationLog:
        with self._sessions() as session:
            _require_app(session, workspace_id, app_id)
            found = session.execute(
                _visible(workspace_id, app_id).where(Conversation.id == conversation_id)
            ).one_or_none()
            if found is None:
                raise ConversationNotFoundError
            messages = session.scalars(
                select(Message)
                .where(Message.workspace_id == workspace_id, Message.conversation_id == conversation_id)
                .order_by(Message.created_at, Message.id)
            ).all()
            files = _file_names(session, workspace_id, conversation_id)
            return ConversationLog(
                conversation=_rows(session, workspace_id, [found])[0],
                messages=tuple(_message(message, files.get(message.id, ())) for message in messages),
            )


def _require_app(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> None:
    mine = exists().where(App.workspace_id == workspace_id, App.id == app_id, App.managed.is_(None))
    if not session.scalar(select(mine)):
        raise AppNotFoundError


def _visible(workspace_id: WorkspaceId, app_id: AppId) -> Select[Conversation, Deployment, EndUser]:
    return (
        select(Conversation, Deployment, EndUser)
        .join(Deployment, Deployment.id == Conversation.deployment_id)
        .join(EndUser, EndUser.id == Conversation.end_user_id)
        .where(
            Conversation.workspace_id == workspace_id,
            Conversation.app_id == app_id,
            Deployment.kind.not_in(HIDDEN_DEPLOYMENT_KINDS),
        )
    )


def _conditions(wanted: ConversationFilter) -> list[Any]:
    of_it = Message.conversation_id == Conversation.id
    conditions: list[Any] = []
    if wanted.deployment_id is not None:
        conditions.append(Conversation.deployment_id == wanted.deployment_id)
    if wanted.since is not None:
        conditions.append(Conversation.updated_at >= wanted.since)
    if wanted.until is not None:
        conditions.append(Conversation.updated_at < wanted.until)
    if wanted.failed:
        conditions.append(exists().where(of_it, Message.status == MessageStatus.FAILED))
    if wanted.search:

        def holds(column: Any) -> Any:
            return column.icontains(wanted.search, autoescape=True)

        said = exists().where(of_it, or_(holds(Message.query), holds(Message.answer)))
        conditions.append(or_(holds(Conversation.title), holds(EndUser.subject), said))
    return conditions


def _rows(session: Session, workspace_id: WorkspaceId, found: Sequence[_Found]) -> tuple[ConversationRow, ...]:
    ids = [conversation.id for conversation, _, _ in found]
    if not ids:
        return ()
    mine = (Message.workspace_id == workspace_id, Message.conversation_id.in_(ids))
    failed = func.sum(case((Message.status == MessageStatus.FAILED, 1), else_=0))
    counts = {
        row[0]: (int(row[1]), int(row[2]))
        for row in session.execute(
            select(Message.conversation_id, func.count(), failed).where(*mine).group_by(Message.conversation_id)
        )
    }
    newest_first = func.row_number().over(
        partition_by=Message.conversation_id, order_by=(Message.created_at.desc(), Message.id.desc())
    )
    newest = select(Message.conversation_id, Message.variables, newest_first.label("place")).where(*mine).subquery()
    names = {
        row[0]: (row[1] or {}).get("user.name")
        for row in session.execute(select(newest.c.conversation_id, newest.c.variables).where(newest.c.place == 1))
    }
    return tuple(
        ConversationRow(
            id=ConversationId(conversation.id),
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            deployment_id=DeploymentId(deployment.id),
            deployment_name=deployment.name,
            deployment_kind=deployment.kind,
            user_subject=user.subject,
            user_name=names.get(conversation.id),
            is_anonymous=user.is_anonymous,
            message_count=counts.get(conversation.id, (0, 0))[0],
            failed_count=counts.get(conversation.id, (0, 0))[1],
        )
        for conversation, deployment, user in found
    )


def _file_names(
    session: Session, workspace_id: WorkspaceId, conversation_id: ConversationId
) -> dict[UUID, tuple[str, ...]]:
    statement = (
        select(MessageAttachment.message_id, UploadedFile.name)
        .join(UploadedFile, UploadedFile.id == MessageAttachment.file_id)
        .join(Message, Message.id == MessageAttachment.message_id)
        .where(MessageAttachment.workspace_id == workspace_id, Message.conversation_id == conversation_id)
        .order_by(MessageAttachment.message_id, MessageAttachment.position)
    )
    names: dict[UUID, tuple[str, ...]] = defaultdict(tuple)
    for message_id, name in session.execute(statement):
        names[message_id] += (name,)
    return names


def _message(message: Message, attachments: tuple[str, ...]) -> LoggedMessage:
    record = run_record(message)
    return LoggedMessage(
        run_id=RunId(message.id),
        query=record.query,
        answer=record.answer,
        status=record.status,
        error_code=record.error_code,
        created_at=message.created_at,
        sources=record.sources,
        tool_calls=record.tool_calls,
        attachments=attachments,
        model_provider=message.model_provider,
        model_name=message.model_name,
        prompt_version=message.prompt_version,
        usage=record.usage,
        latency_ms=message.latency_ms,
    )
