"""Chat over Server-Sent Events (contract: docs/CHAT_STREAMING.md).

The handler only relays: the run executes in a worker and its events arrive through the run's Redis stream.
The relay is `async` (see `controllers/chat_stream.py`), so a waiting stream holds no thread.
"""

from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from controllers.chat_stream import (
    LAST_EVENT_ID_HEADER,
    LAST_EVENT_ID_MAX_LENGTH,
    SSE_RESPONSE,
    START_POSITION,
    EventStreamResponse,
    stream,
)
from controllers.widget.session import WidgetCallerDep
from enums.approvals import ApprovalDecision, ApprovalStatus, InputAction, InputKind
from enums.chat import MessageStatus, ToolCallStatus
from enums.tools import ToolErrorCode
from extensions.application_services import ApplicationServices
from extensions.dependencies import ServicesDep
from libs.caller import ChatCaller
from services.approvals.contracts import ApprovalId
from services.chat.contracts import (
    AnsweredQuestion,
    ConversationHistory,
    ConversationId,
    ConversationSummary,
    RunId,
    ToolCallRecord,
)
from services.chat.events import InputOptionView, InputRequest, RetrievedSource
from services.chat.service import MAX_CONVERSATION_LIST_LIMIT, MAX_QUESTION_LENGTH, shown_source

router = APIRouter(prefix="/widget/api", tags=["chat"])

REFUSALS: dict[str, Literal["rejected", "expired"]] = {
    ToolErrorCode.APPROVAL_REJECTED: "rejected",
    ToolErrorCode.APPROVAL_EXPIRED: "expired",
}


class ChatRequest(BaseModel):
    conversation_id: UUID | None = Field(default=None, description="Omit to start a new conversation.")
    query: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)


class ToolCallSummaryResponse(BaseModel):
    """A tool call as end users see it: the tool and how it ended. Arguments and results stay with admins."""

    tool: str
    label: str | None = Field(default=None, description="What the admin calls this tool; show it instead of `tool`.")
    status: ToolCallStatus
    refusal: Literal["rejected", "expired"] | None = Field(
        default=None, description="Set when the call failed because it was not approved."
    )
    position: int = Field(default=0, description="Characters (code points) of `answer` written before the call.")


class AnsweredQuestionResponse(BaseModel):
    """A question the run asked and the answer it got; secret values read `provided`."""

    kind: InputKind
    message: str
    options: list[InputOptionView] = Field(default_factory=list)
    multiple: bool = False
    form: dict[str, Any] | None = None
    action: InputAction
    content: dict[str, Any] | None = None
    timed_out: bool = False


def question_summaries(questions: Iterable[AnsweredQuestion]) -> list[AnsweredQuestionResponse]:
    return [
        AnsweredQuestionResponse(
            kind=q.kind,
            message=q.message,
            options=[InputOptionView(id=o.id, label=o.label) for o in q.options],
            multiple=q.multiple,
            form=None if q.form is None else dict(q.form),
            action=q.answer.action,
            content=None if q.answer.content is None else dict(q.answer.content),
            timed_out=q.answer.timed_out,
        )
        for q in questions
    ]


def tool_call_summaries(calls: Iterable[ToolCallRecord]) -> list[ToolCallSummaryResponse]:
    return [
        ToolCallSummaryResponse(
            tool=call.tool,
            label=call.label,
            status=call.status,
            refusal=REFUSALS.get(call.error_code or ""),
            position=call.position,
        )
        for call in calls
    ]


class RunStateResponse(BaseModel):
    run_id: UUID
    conversation_id: UUID
    status: MessageStatus
    answer: str
    error_code: str | None = Field(description="Set when the run failed; same codes as `error` events.")
    sources: list[RetrievedSource] = Field(
        default_factory=list, description="As in the `retrieval` event; empty when the app hides sources."
    )
    tool_calls: list[ToolCallSummaryResponse] = Field(default_factory=list, description="In call order.")
    input_required: list[InputRequest] = Field(
        default_factory=list, description="What a `waiting` run waits for, as in the `input_required` event."
    )


def run_state(services: ApplicationServices, caller: ChatCaller, run_id: RunId) -> RunStateResponse:
    run = services.chat.run(caller, run_id)
    waiting = run.status is MessageStatus.WAITING
    return RunStateResponse(
        run_id=run.run_id,
        conversation_id=run.conversation_id,
        status=run.status,
        answer=run.answer,
        error_code=run.error_code,
        sources=[shown_source(source) for source in run.sources],
        tool_calls=tool_call_summaries(run.tool_calls),
        input_required=list(services.approvals.open_requests(run)) if waiting else [],
    )


class ConfirmationRequest(BaseModel):
    decision: ApprovalDecision


class ConfirmationResponse(BaseModel):
    request_id: UUID
    status: ApprovalStatus


def confirm(
    services: ApplicationServices, caller: ChatCaller, run_id: UUID, request_id: UUID, body: ConfirmationRequest
) -> ConfirmationResponse:
    run = services.chat.run(caller, RunId(run_id))
    decided = services.approvals.confirm(caller, run, ApprovalId(request_id), body.decision)
    return ConfirmationResponse(request_id=decided.id, status=decided.status)


class InputAnswerRequest(BaseModel):
    """An answer to a question, or to an approval meant for the end user (spec P4-01)."""

    action: InputAction = Field(description="`accept` with `content`, `decline`, or `cancel` (questions only).")
    content: dict[str, Any] | None = Field(
        default=None,
        description='With `accept`: nothing for `confirm`, `{"choice": [ids]}` for `choose`, the values for `form`. '
        "Secret fields are sent here too, from their own dialog, and are never shown again.",
    )


def answer_input(
    services: ApplicationServices, caller: ChatCaller, run_id: UUID, request_id: UUID, body: InputAnswerRequest
) -> ConfirmationResponse:
    run = services.chat.run(caller, RunId(run_id))
    answered = services.approvals.answer(caller, run, ApprovalId(request_id), body.action, body.content)
    return ConfirmationResponse(request_id=answered.id, status=answered.status)


class ConversationSummaryResponse(BaseModel):
    id: UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class StoredMessageResponse(BaseModel):
    run_id: UUID
    query: str
    answer: str
    status: MessageStatus
    error_code: str | None
    sources: list[RetrievedSource] = Field(default_factory=list)
    tool_calls: list[ToolCallSummaryResponse] = Field(default_factory=list)
    questions: list[AnsweredQuestionResponse] = Field(default_factory=list)
    created_at: datetime


class ConversationMessagesResponse(BaseModel):
    conversation: ConversationSummaryResponse
    messages: list[StoredMessageResponse]


def _conversation_summary(record: ConversationSummary) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=record.id,
        title=record.title,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.post("/chat", response_class=EventStreamResponse, responses=SSE_RESPONSE)
async def chat(body: ChatRequest, caller: WidgetCallerDep, services: ServicesDep) -> EventStreamResponse:
    """Ask a question; the response is the run's event stream."""
    conversation = ConversationId(body.conversation_id) if body.conversation_id else None
    started = await run_in_threadpool(services.chat.start, caller, conversation, body.query)
    return stream(services, started.run_id, started.read_from)


@router.get("/runs/{run_id}/events", response_class=EventStreamResponse, responses=SSE_RESPONSE)
async def resume_events(
    run_id: UUID,
    caller: WidgetCallerDep,
    services: ServicesDep,
    last_event_id: Annotated[
        str | None, Header(alias=LAST_EVENT_ID_HEADER, max_length=LAST_EVENT_ID_MAX_LENGTH)
    ] = None,
) -> EventStreamResponse:
    """Reconnect to a run's events after `Last-Event-ID` (or from the start)."""
    run = await run_in_threadpool(services.chat.run, caller, RunId(run_id))
    return stream(services, run.run_id, last_event_id or START_POSITION)


@router.get("/runs/{run_id}", response_model=RunStateResponse)
def get_run(run_id: UUID, caller: WidgetCallerDep, services: ServicesDep) -> RunStateResponse:
    """The run's stored state: the final answer once it has finished, also after its stream expired."""
    return run_state(services, caller, RunId(run_id))


@router.post("/runs/{run_id}/approvals/{request_id}", response_model=ConfirmationResponse)
def confirm_tool_call(
    run_id: UUID, request_id: UUID, body: ConfirmationRequest, caller: WidgetCallerDep, services: ServicesDep
) -> ConfirmationResponse:
    """Confirm or cancel a tool call of the caller's own run. Afterwards, follow the run's events again."""
    return confirm(services, caller, run_id, request_id, body)


@router.post("/runs/{run_id}/inputs/{request_id}", response_model=ConfirmationResponse)
def answer_input_request(
    run_id: UUID, request_id: UUID, body: InputAnswerRequest, caller: WidgetCallerDep, services: ServicesDep
) -> ConfirmationResponse:
    """Answer what the caller's own run asks. Afterwards, follow the run's events again."""
    return answer_input(services, caller, run_id, request_id, body)


@router.post("/runs/{run_id}/stop", status_code=status.HTTP_202_ACCEPTED)
def stop_run(run_id: UUID, caller: WidgetCallerDep, services: ServicesDep) -> None:
    """Ask the worker to stop; the stream then ends with a `stopped` event. A waiting run stops at once."""
    services.chat.stop(caller, RunId(run_id))


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def list_widget_conversations(
    caller: WidgetCallerDep,
    services: ServicesDep,
    limit: Annotated[int, Query(ge=1, le=MAX_CONVERSATION_LIST_LIMIT)] = 50,
) -> list[ConversationSummaryResponse]:
    """List the caller's past conversations on this deployment, newest activity first."""
    return [_conversation_summary(row) for row in services.chat.list_conversations(caller, limit)]


@router.get("/conversations/{conversation_id}/messages", response_model=ConversationMessagesResponse)
def get_widget_conversation_messages(
    conversation_id: UUID,
    caller: WidgetCallerDep,
    services: ServicesDep,
) -> ConversationMessagesResponse:
    """Load the chronological message history of one conversation owned by the caller on this deployment."""
    history: ConversationHistory = services.chat.conversation_history(caller, ConversationId(conversation_id))
    return ConversationMessagesResponse(
        conversation=_conversation_summary(history.conversation),
        messages=[
            StoredMessageResponse(
                run_id=msg.run_id,
                query=msg.query,
                answer=msg.answer,
                status=msg.status,
                error_code=msg.error_code,
                sources=[shown_source(source) for source in msg.sources],
                tool_calls=tool_call_summaries(msg.tool_calls),
                questions=question_summaries(msg.questions),
                created_at=msg.created_at,
            )
            for msg in history.messages
        ],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_widget_conversation(
    conversation_id: UUID,
    caller: WidgetCallerDep,
    services: ServicesDep,
) -> None:
    """Delete one conversation and its messages owned by the caller on this deployment."""
    services.chat.delete_conversation(caller, ConversationId(conversation_id))
