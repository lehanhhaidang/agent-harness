"""SQL implementations of `ConversationStore`, `RunStore`, and `ChatConfigSource`."""

from dataclasses import replace
from datetime import date, datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, case, delete, exists, func, or_, select, tuple_, update
from sqlalchemy.orm import Session, sessionmaker

from enums.chat import TERMINAL_STATUSES, MessageStatus, ToolCallStatus
from enums.deployments import DeploymentKind
from libs.caller import AppId, DeploymentId, EndUserId, WorkspaceId
from libs.clock import utcnow
from models import (
    App,
    AppRetrievalSettings,
    Conversation,
    Deployment,
    Message,
    MessageAttachment,
    PromptVersion,
    RunState,
)
from repositories.workspace_access import workspace_open
from services.chat.citations import without_citations
from services.chat.contracts import (
    ChatConfig,
    ChatNotConfiguredError,
    ConversationHistory,
    ConversationId,
    ConversationNotFoundError,
    ConversationSummary,
    MessageSource,
    NewRun,
    Owner,
    RunId,
    RunNotFoundError,
    RunOutcome,
    RunRecord,
    StoredMessage,
    ToolCallRecord,
    Turn,
)
from services.chat.events import Usage
from services.chat.usage import DailyUsage
from services.files.contracts import FileId

NO_QUESTION = "(A background job reported.)"
"""Stands for the question of a posted message whose turn before it is not in the history."""


def run_record(message: Message, attachment_file_ids: tuple[FileId, ...] = ()) -> RunRecord:
    return RunRecord(
        run_id=RunId(message.id),
        conversation_id=ConversationId(message.conversation_id),
        owner=Owner(
            workspace_id=WorkspaceId(message.workspace_id),
            app_id=AppId(message.app_id),
            deployment_id=DeploymentId(message.deployment_id),
            end_user_id=EndUserId(message.end_user_id),
        ),
        query=message.query,
        variables={str(k): str(v) for k, v in message.variables.items()},
        status=message.status,
        answer=message.answer,
        error_code=message.error_code,
        sources=tuple(source_record(item) for item in message.sources),
        tool_calls=tuple(_tool_call(item) for item in message.tool_calls),
        attachment_file_ids=attachment_file_ids,
        parent_run_id=RunId(message.parent_run_id) if message.parent_run_id else None,
        usage=Usage(
            input_tokens=message.input_tokens,
            output_tokens=message.output_tokens,
            cache_read_tokens=message.cache_read_tokens,
            cache_write_tokens=message.cache_write_tokens,
        ),
        latency_ms=message.latency_ms or 0,
    )


def _with_posts(turns: list[Turn]) -> list[Turn]:
    """Messages the agent added without a question become part of the answer before them: models refuse an empty
    question. The turn takes the later id, so a summary that covers it covers both."""
    told: list[Turn] = []
    for turn in turns:
        if turn.query:
            told.append(turn)
        elif told:
            told[-1] = replace(told[-1], answer=f"{told[-1].answer}\n\n{turn.answer}", run_id=turn.run_id)
        else:
            told.append(replace(turn, query=NO_QUESTION))
    return told


def outcome_values(result: RunOutcome) -> dict[str, Any]:
    """The message columns that hold what a run did so far, written when it waits and when it ends."""
    return {
        "error_code": result.error_code,
        "model_provider": result.provider,
        "model_name": result.model,
        "prompt_version": result.prompt_version,
        "input_tokens": result.usage.input_tokens,
        "output_tokens": result.usage.output_tokens,
        "cache_read_tokens": result.usage.cache_read_tokens,
        "cache_write_tokens": result.usage.cache_write_tokens,
        "latency_ms": result.latency_ms,
        "sources": [source_json(source) for source in result.sources],
        "tool_calls": [_tool_call_json(call) for call in result.tool_calls],
        "tool_notices": [{"code": n.code, "subject": n.subject} for n in result.tool_notices],
        "updated_at": utcnow(),
    }


def source_record(item: dict[str, Any]) -> MessageSource:
    def uuid_or_none(value: object) -> UUID | None:
        return UUID(str(value)) if value else None

    return MessageSource(
        position=int(item["position"]),
        knowledge_base_id=UUID(str(item["knowledge_base_id"])),
        document_id=uuid_or_none(item.get("document_id")),
        document_name=str(item.get("document_name", "")),
        segment_id=uuid_or_none(item.get("segment_id")),
        page=item.get("page"),
        score=float(item.get("score", 0.0)),
        content=str(item.get("content", "")),
        cited=item.get("cited"),
        cited_at=tuple(item.get("cited_at") or ()),
        heading=str(item.get("heading", "")),
    )


def source_json(source: MessageSource) -> dict[str, Any]:
    return {
        "position": source.position,
        "knowledge_base_id": str(source.knowledge_base_id),
        "document_id": str(source.document_id) if source.document_id else None,
        "document_name": source.document_name,
        "segment_id": str(source.segment_id) if source.segment_id else None,
        "page": source.page,
        "score": source.score,
        "content": source.content,
        "cited": source.cited,
        "cited_at": list(source.cited_at),
        "heading": source.heading,
    }


def _tool_call_json(call: ToolCallRecord) -> dict[str, Any]:
    return {
        "call_id": call.call_id,
        "tool": call.tool,
        "arguments": dict(call.arguments),
        "status": call.status.value,
        "result": call.result,
        "error_code": call.error_code,
        "latency_ms": call.latency_ms,
        "label": call.label,
        "position": call.position,
    }


def _tool_call(item: dict[str, Any]) -> ToolCallRecord:
    return ToolCallRecord(
        call_id=str(item["call_id"]),
        tool=str(item["tool"]),
        arguments=dict(item.get("arguments") or {}),
        status=ToolCallStatus(item["status"]),
        result=str(item.get("result", "")),
        error_code=item.get("error_code"),
        latency_ms=int(item.get("latency_ms", 0)),
        label=item.get("label"),
        position=int(item.get("position", 0)),
    )


def _owned(owner: Owner) -> list[Any]:
    return [
        Message.workspace_id == owner.workspace_id,
        Message.app_id == owner.app_id,
        Message.deployment_id == owner.deployment_id,
        Message.end_user_id == owner.end_user_id,
    ]


def _load_attachments(session: Session, workspace_id: UUID, message_id: UUID) -> tuple[FileId, ...]:
    statement = (
        select(MessageAttachment.file_id)
        .where(MessageAttachment.workspace_id == workspace_id, MessageAttachment.message_id == message_id)
        .order_by(MessageAttachment.position)
    )
    return tuple(FileId(fid) for fid in session.scalars(statement))


def _shown_parts(session: Session, owner: Owner) -> tuple[bool, bool]:
    """Whether the app shows end users the sources and the tool calls of an answer."""
    mine = (AppRetrievalSettings.workspace_id == owner.workspace_id, AppRetrievalSettings.app_id == owner.app_id)
    settings = session.scalar(select(AppRetrievalSettings.settings).where(*mine))
    tools = session.scalar(
        select(App.show_tool_activity).where(App.workspace_id == owner.workspace_id, App.id == owner.app_id)
    )
    return bool((settings or {}).get("show_sources", True)), bool(tools)


MAX_CHAIN = 20


class SqlChatStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    # ConversationStore

    def start_conversation(self, owner: Owner, title: str | None = None, scope: str | None = None) -> ConversationId:
        with self._sessions.begin() as session:
            row = Conversation(
                workspace_id=owner.workspace_id,
                app_id=owner.app_id,
                deployment_id=owner.deployment_id,
                end_user_id=owner.end_user_id,
                title=title,
                scope=scope,
            )
            session.add(row)
            session.flush()
            return ConversationId(row.id)

    def conversation_exists(self, owner: Owner, conversation_id: ConversationId) -> bool:
        statement = select(
            exists().where(
                Conversation.id == conversation_id,
                Conversation.workspace_id == owner.workspace_id,
                Conversation.app_id == owner.app_id,
                Conversation.deployment_id == owner.deployment_id,
                Conversation.end_user_id == owner.end_user_id,
            )
        )
        with self._sessions() as session:
            return bool(session.scalar(statement))

    def latest_conversation(self, owner: Owner, scope: str | None = None) -> ConversationId | None:
        statement = (
            select(Conversation.id)
            .where(
                Conversation.workspace_id == owner.workspace_id,
                Conversation.app_id == owner.app_id,
                Conversation.deployment_id == owner.deployment_id,
                Conversation.end_user_id == owner.end_user_id,
                Conversation.scope == scope,
            )
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(1)
        )
        with self._sessions() as session:
            found = session.scalar(statement)
            return ConversationId(found) if found is not None else None

    def create_run(self, owner: Owner, conversation_id: ConversationId, run: NewRun) -> RunId:
        now = utcnow()
        with self._sessions.begin() as session:
            session.execute(
                update(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.workspace_id == owner.workspace_id,
                    Conversation.app_id == owner.app_id,
                    Conversation.deployment_id == owner.deployment_id,
                    Conversation.end_user_id == owner.end_user_id,
                )
                .values(updated_at=now)
            )
            row = Message(
                workspace_id=owner.workspace_id,
                app_id=owner.app_id,
                deployment_id=owner.deployment_id,
                conversation_id=conversation_id,
                end_user_id=owner.end_user_id,
                query=run.query,
                variables=dict(run.variables),
                parent_run_id=run.parent_run_id,
            )
            if run.id is not None:
                row.id = run.id
            session.add(row)
            session.flush()
            if run.attachment_file_ids:
                session.add_all(
                    [
                        MessageAttachment(
                            workspace_id=owner.workspace_id,
                            app_id=owner.app_id,
                            message_id=row.id,
                            file_id=file_id,
                            position=index,
                        )
                        for index, file_id in enumerate(run.attachment_file_ids)
                    ]
                )
            return RunId(row.id)

    def post(self, workspace_id: WorkspaceId, conversation_id: ConversationId, message_id: RunId, text: str) -> bool:
        now = utcnow()
        with self._sessions.begin() as session:
            conversation = session.scalar(
                select(Conversation)
                .where(Conversation.id == conversation_id, Conversation.workspace_id == workspace_id)
                .with_for_update()
            )
            if conversation is None:
                return False
            if session.get(Message, message_id) is None:
                row = Message(
                    workspace_id=workspace_id,
                    app_id=conversation.app_id,
                    deployment_id=conversation.deployment_id,
                    conversation_id=conversation.id,
                    end_user_id=conversation.end_user_id,
                    query="",
                    status=MessageStatus.SUCCEEDED,
                    answer=text,
                    finished_at=now,
                )
                row.id = message_id
                session.add(row)
                conversation.updated_at = now
            return conversation.scope is not None

    def get_run(self, owner: Owner, run_id: RunId) -> RunRecord:
        with self._sessions() as session:
            row = session.scalar(select(Message).where(Message.id == run_id, *_owned(owner)))
            if row is None:
                raise RunNotFoundError
            attachments = _load_attachments(session, owner.workspace_id, row.id)
            sources, tools = _shown_parts(session, owner)
            record = run_record(row, attachments)
            return replace(
                record, sources=record.sources if sources else (), tool_calls=record.tool_calls if tools else ()
            )

    def is_history_enabled(self, owner: Owner) -> bool:
        statement = select(Deployment.history_enabled).where(
            Deployment.workspace_id == owner.workspace_id,
            Deployment.app_id == owner.app_id,
            Deployment.id == owner.deployment_id,
            Deployment.enabled.is_(True),
            workspace_open(owner.workspace_id),
        )
        with self._sessions() as session:
            # Fail closed: a deleted or disabled deployment serves no history to tokens issued before.
            return bool(session.scalar(statement))

    def list_conversations(self, owner: Owner, limit: int) -> list[ConversationSummary]:
        statement = (
            select(Conversation)
            .where(
                Conversation.workspace_id == owner.workspace_id,
                Conversation.app_id == owner.app_id,
                Conversation.deployment_id == owner.deployment_id,
                Conversation.end_user_id == owner.end_user_id,
            )
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(limit)
        )
        with self._sessions() as session:
            return [
                ConversationSummary(
                    id=ConversationId(row.id),
                    title=row.title,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
                for row in session.scalars(statement)
            ]

    def get_conversation_history(self, owner: Owner, conversation_id: ConversationId) -> ConversationHistory:
        conv_stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.workspace_id == owner.workspace_id,
            Conversation.app_id == owner.app_id,
            Conversation.deployment_id == owner.deployment_id,
            Conversation.end_user_id == owner.end_user_id,
        )
        msg_stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id, *_owned(owner))
            .order_by(Message.created_at.asc(), Message.id.asc())
        )
        with self._sessions() as session:
            conv = session.scalar(conv_stmt)
            if conv is None:
                raise ConversationNotFoundError
            sources_shown, tools_shown = _shown_parts(session, owner)
            messages = tuple(
                StoredMessage(
                    run_id=RunId(row.id),
                    query=row.query,
                    answer=row.answer,
                    status=row.status,
                    error_code=row.error_code,
                    sources=tuple(source_record(item) for item in row.sources) if sources_shown else (),
                    created_at=row.created_at,
                    tool_calls=tuple(_tool_call(item) for item in row.tool_calls) if tools_shown else (),
                )
                for row in session.scalars(msg_stmt)
            )
            return ConversationHistory(
                conversation=ConversationSummary(
                    id=ConversationId(conv.id),
                    title=conv.title,
                    created_at=conv.created_at,
                    updated_at=conv.updated_at,
                ),
                messages=messages,
            )

    def delete_conversation(self, owner: Owner, conversation_id: ConversationId) -> None:
        statement = delete(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.workspace_id == owner.workspace_id,
            Conversation.app_id == owner.app_id,
            Conversation.deployment_id == owner.deployment_id,
            Conversation.end_user_id == owner.end_user_id,
        )
        with self._sessions.begin() as session:
            if cast(CursorResult[Any], session.execute(statement)).rowcount == 0:
                raise ConversationNotFoundError

    # RunStore

    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]:
        """Walks `parent_run_id` links; stops after `MAX_CHAIN` runs, which no allowed depth reaches."""
        chain: list[AppId] = []
        current: UUID | None = run_id
        with self._sessions() as session:
            while current is not None and len(chain) < MAX_CHAIN:
                row = session.execute(
                    select(Message.app_id, Message.parent_run_id).where(Message.id == current)
                ).first()
                if row is None:
                    break
                chain.append(AppId(row.app_id))
                current = row.parent_run_id
        return tuple(chain)

    def load(self, run_id: RunId) -> RunRecord | None:
        with self._sessions() as session:
            row = session.get(Message, run_id)
            if row is None:
                return None
            attachments = _load_attachments(session, row.workspace_id, row.id)
            return run_record(row, attachments)

    def claim(self, run_id: RunId) -> bool:
        statement = (
            update(Message)
            .where(Message.id == run_id, Message.status == MessageStatus.PENDING)
            .values(status=MessageStatus.RUNNING, updated_at=utcnow())
        )
        with self._sessions.begin() as session:
            return cast(CursorResult[Any], session.execute(statement)).rowcount == 1

    def history(self, run: RunRecord, limit: int, *, after: RunId | None = None, settled: bool = False) -> list[Turn]:
        mine = (Message.conversation_id == run.conversation_id, *_owned(run.owner))
        statement = (
            select(Message.id, Message.query, Message.answer, Message.tool_calls, Message.sources)
            .where(*mine, Message.status == MessageStatus.SUCCEEDED)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        if after is not None:
            place = select(Message.created_at, Message.id).where(*mine, Message.id == after).scalar_subquery()
            statement = statement.where(tuple_(Message.created_at, Message.id) > place)
        if settled:
            unfinished = (
                select(func.min(Message.created_at))
                .where(*mine, Message.status.not_in(TERMINAL_STATUSES))
                .scalar_subquery()
            )
            statement = statement.where(or_(unfinished.is_(None), Message.created_at < unfinished))
        with self._sessions() as session:
            rows = session.execute(statement).all()
        return _with_posts(
            [
                Turn(
                    query=query,
                    answer=without_citations(answer, [source_record(item) for item in sources or ()]),
                    tool_calls=tuple(_tool_call(item) for item in calls or ()),
                    run_id=RunId(message_id),
                )
                for message_id, query, answer, calls, sources in reversed(rows)
            ]
        )

    def finish(self, run_id: RunId, status: MessageStatus, answer: str, result: RunOutcome) -> None:
        statement = (
            update(Message)
            .where(Message.id == run_id, Message.status == MessageStatus.RUNNING)
            .values(status=status, answer=answer, finished_at=utcnow(), **outcome_values(result))
        )
        with self._sessions.begin() as session:
            # The state row is locked before the message, as everywhere else (see `SqlApprovalStore`).
            state = session.scalar(select(RunState).where(RunState.run_id == run_id).with_for_update())
            if cast(CursorResult[Any], session.execute(statement)).rowcount == 1 and state is not None:
                session.delete(state)


class SqlChatConfigSource:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def resolve(self, owner: Owner) -> ChatConfig:
        with self._sessions() as session:
            kind = session.scalar(
                select(Deployment.kind).where(
                    Deployment.workspace_id == owner.workspace_id,
                    Deployment.app_id == owner.app_id,
                    Deployment.id == owner.deployment_id,
                )
            )
            app = session.scalar(
                select(App).where(
                    App.workspace_id == owner.workspace_id,
                    App.id == owner.app_id,
                    workspace_open(App.workspace_id),
                )
            )
            if app is None:
                raise ChatNotConfiguredError
            if kind is DeploymentKind.PLAYGROUND:
                template, version = app.draft_prompt, None
            else:
                published = session.scalar(
                    select(PromptVersion).where(
                        PromptVersion.app_id == app.id, PromptVersion.version == app.published_version
                    )
                )
                if published is None:
                    raise ChatNotConfiguredError
                template, version = published.content, published.version
        provider = app.model_provider
        model = app.model_name
        if not template.strip() or not provider or not model:
            raise ChatNotConfiguredError
        return ChatConfig(
            prompt_template=template,
            prompt_version=version,
            provider=provider,
            model=model,
            memory_tokens=app.memory_tokens,
            summarize_history=app.summarize_history,
        )


class SqlUsageStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def daily(self, workspace_id: WorkspaceId, app_id: AppId, since: datetime) -> list[DailyUsage]:
        day = func.date(Message.created_at).label("day")
        statement = (
            select(
                day,
                func.count(Message.id),
                func.sum(case((Message.status == MessageStatus.FAILED, 1), else_=0)),
                func.sum(Message.input_tokens),
                func.sum(Message.output_tokens),
                func.sum(Message.cache_read_tokens),
                func.sum(Message.cache_write_tokens),
            )
            .where(
                Message.workspace_id == workspace_id,
                Message.app_id == app_id,
                Message.created_at >= since,
                Message.status.in_(TERMINAL_STATUSES),
                Message.query != "",  # what a background job posted
                # An evaluation reports its own tokens; this is what the agent's users cost.
                Message.deployment_id.not_in(
                    select(Deployment.id).where(
                        Deployment.app_id == app_id, Deployment.kind == DeploymentKind.EVALUATION
                    )
                ),
            )
            .group_by(day)
            .order_by(day)
        )
        with self._sessions() as session:
            rows = session.execute(statement).all()
        return [
            DailyUsage(
                day=row[0] if isinstance(row[0], date) else date.fromisoformat(str(row[0])),
                messages=int(row[1]),
                failed=int(row[2] or 0),
                input_tokens=int(row[3] or 0),
                output_tokens=int(row[4] or 0),
                cache_read_tokens=int(row[5] or 0),
                cache_write_tokens=int(row[6] or 0),
            )
            for row in rows
        ]
