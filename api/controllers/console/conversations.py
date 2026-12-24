"""What people asked an agent, for its admins to read (spec AC-03)."""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel, Field

from controllers.console.admission import AdminDep
from controllers.widget.chat import AnsweredQuestionResponse, question_summaries
from enums.chat import MessageStatus, ToolCallStatus
from enums.deployments import DeploymentKind
from extensions.dependencies import ServicesDep
from libs.caller import AppId, DeploymentId
from services.chat.citations import shown_sources
from services.chat.contracts import ConversationId, ToolCallRecord
from services.chat.events import RetrievedSource
from services.chat.logs import MAX_PAGE, SEARCH_LENGTH, ConversationFilter, ConversationRow, LoggedMessage

router = APIRouter(prefix="/console/api/apps/{app_id}/conversations", tags=["conversations"])


class ConversationDeploymentResponse(BaseModel):
    id: UUID
    name: str
    kind: DeploymentKind


class ConversationUserResponse(BaseModel):
    subject: str
    name: str | None = Field(description="The verified `name` claim, when the host sends one.")
    is_anonymous: bool


class ConversationRowResponse(BaseModel):
    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime = Field(description="When the last question was asked.")
    deployment: ConversationDeploymentResponse
    user: ConversationUserResponse
    message_count: int
    failed_count: int


class LoggedToolCallResponse(BaseModel):
    tool: str
    label: str | None
    status: ToolCallStatus
    error_code: str | None
    arguments: dict[str, Any]
    result: str = Field(description="What the model received.")
    latency_ms: int
    position: int = Field(description="Characters (code points) of `answer` written before the call.")


class LoggedMessageResponse(BaseModel):
    run_id: UUID
    query: str
    answer: str
    status: MessageStatus
    error_code: str | None
    created_at: datetime
    sources: list[RetrievedSource] = Field(description="The cited ones, also when the app hides sources.")
    tool_calls: list[LoggedToolCallResponse] = Field(description="In call order, also when the app hides them.")
    questions: list[AnsweredQuestionResponse]
    attachments: list[str] = Field(description="File names.")
    model_provider: str | None
    model_name: str | None
    prompt_version: int | None
    input_tokens: int
    output_tokens: int
    latency_ms: int | None


class ConversationDetailResponse(BaseModel):
    conversation: ConversationRowResponse
    messages: list[LoggedMessageResponse] = Field(description="Oldest first.")


class ConversationQuery(BaseModel):
    deployment_id: UUID | None = None
    since: AwareDatetime | None = Field(default=None, description="Last active at this moment or later.")
    until: AwareDatetime | None = Field(default=None, description="Last active before this moment.")
    search: str = Field(
        default="", max_length=SEARCH_LENGTH, description="In the title, the user's id, questions, and answers."
    )
    failed: bool = Field(default=False, description="Only conversations with a failed answer.")
    before: UUID | None = Field(default=None, description="The last conversation received, for the next page.")
    limit: int = Field(default=50, ge=1, le=MAX_PAGE)


@router.get("", response_model=list[ConversationRowResponse])
def list_app_conversations(
    app_id: UUID, caller: AdminDep, services: ServicesDep, query: Annotated[ConversationQuery, Query()]
) -> list[ConversationRowResponse]:
    """Last active first, without playground, evaluation, workflow, and agent-as-tool runs."""
    wanted = ConversationFilter(
        deployment_id=DeploymentId(query.deployment_id) if query.deployment_id else None,
        since=query.since,
        until=query.until,
        search=query.search,
        failed=query.failed,
        before=ConversationId(query.before) if query.before else None,
    )
    return [_row(row) for row in services.conversation_logs.search(caller, AppId(app_id), wanted, query.limit)]


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
def get_app_conversation(
    app_id: UUID, conversation_id: UUID, caller: AdminDep, services: ServicesDep
) -> ConversationDetailResponse:
    """One conversation with everything its runs stored."""
    log = services.conversation_logs.read(caller, AppId(app_id), ConversationId(conversation_id))
    return ConversationDetailResponse(
        conversation=_row(log.conversation), messages=[_message(message) for message in log.messages]
    )


def _row(row: ConversationRow) -> ConversationRowResponse:
    return ConversationRowResponse(
        id=row.id,
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
        deployment=ConversationDeploymentResponse(
            id=row.deployment_id, name=row.deployment_name, kind=row.deployment_kind
        ),
        user=ConversationUserResponse(subject=row.user_subject, name=row.user_name, is_anonymous=row.is_anonymous),
        message_count=row.message_count,
        failed_count=row.failed_count,
    )


def _message(message: LoggedMessage) -> LoggedMessageResponse:
    return LoggedMessageResponse(
        run_id=message.run_id,
        query=message.query,
        answer=message.answer,
        status=message.status,
        error_code=message.error_code,
        created_at=message.created_at,
        sources=shown_sources(message.sources),
        tool_calls=[_tool_call(call) for call in message.tool_calls],
        questions=question_summaries(message.questions),
        attachments=list(message.attachments),
        model_provider=message.model_provider,
        model_name=message.model_name,
        prompt_version=message.prompt_version,
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
        latency_ms=message.latency_ms,
    )


def _tool_call(call: ToolCallRecord) -> LoggedToolCallResponse:
    return LoggedToolCallResponse(
        tool=call.tool,
        label=call.label,
        status=call.status,
        error_code=call.error_code,
        arguments=dict(call.arguments),
        result=call.result,
        latency_ms=call.latency_ms,
        position=call.position,
    )
