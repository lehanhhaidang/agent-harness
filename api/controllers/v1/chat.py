"""Headless `/v1` API: chat from a server with an API key (spec P2-06).

`POST /v1/chat/messages` starts a run like the widget. `blocking` (the default) waits for the terminal event and
returns JSON; `streaming` returns the same Server-Sent Events as the widget. Waits are `async` (see
`controllers/chat_stream.py`); database work runs in the threadpool through `run_in_threadpool`.
"""

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from controllers.chat_stream import (
    LAST_EVENT_ID_HEADER,
    LAST_EVENT_ID_MAX_LENGTH,
    SSE_RESPONSE,
    START_POSITION,
    EventStreamResponse,
    stream,
    wait_for_end,
)
from controllers.widget.chat import (
    ConfirmationRequest,
    ConfirmationResponse,
    ConversationMessagesResponse,
    ConversationSummaryResponse,
    InputAnswerRequest,
    RunStateResponse,
    StoredMessageResponse,
    answer_input,
    confirm,
    question_summaries,
    run_state,
    tool_call_summaries,
)
from enums.chat import MessageStatus
from extensions.application_services import ApplicationServices
from extensions.dependencies import ServicesDep
from services.api_keys.service import MAX_EXTERNAL_USER_ID_LENGTH, ApiCaller
from services.chat.citations import shown_sources
from services.chat.contracts import ConversationId, RunId
from services.chat.events import InputRequest, InputRequired, MessageEnd, RetrievedSource, RunError, Usage
from services.chat.service import LATEST_CONVERSATION, MAX_CONVERSATION_LIST_LIMIT, MAX_QUESTION_LENGTH

router = APIRouter(prefix="/v1", tags=["v1"])
bearer = HTTPBearer(auto_error=False, description="An API key of an `api` deployment (`harness_sk_…`).")
USER_TOKEN_HEADER = "X-Harness-User-Token"
MAX_EXTERNAL_USER_ID = MAX_EXTERNAL_USER_ID_LENGTH


@dataclass(frozen=True, slots=True)
class ApiCredentials:
    secret: str | None
    user_token: str | None


def api_credentials(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    user_token: Annotated[str | None, Header(alias=USER_TOKEN_HEADER, max_length=8192)] = None,
) -> ApiCredentials:
    return ApiCredentials(secret=credentials.credentials if credentials else None, user_token=user_token)


CredentialsDep = Annotated[ApiCredentials, Depends(api_credentials)]


def admit_api_caller(
    services: ServicesDep,
    credentials: CredentialsDep,
    external_user_id: Annotated[str | None, Query(max_length=MAX_EXTERNAL_USER_ID)] = None,
) -> ApiCaller:
    """The caller of a read or stop request; `external_user_id` selects the user of a server key."""
    return services.api_admission.admit(
        credentials.secret, external_user_id=external_user_id, user_token=credentials.user_token
    )


ApiCallerDep = Annotated[ApiCaller, Depends(admit_api_caller)]


class ChatMessageRequest(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    conversation_id: UUID | Literal["latest"] | None = Field(
        default=None,
        description='Continue this conversation; `"latest"` continues the most recent one; omit to start one.',
    )
    external_user_id: str | None = Field(
        default=None,
        max_length=MAX_EXTERNAL_USER_ID,
        description="Server keys only: who is asking (for example a Telegram chat id).",
    )
    response_mode: Literal["blocking", "streaming"] = "blocking"


class ChatMessageResponse(BaseModel):
    run_id: UUID
    conversation_id: UUID
    status: MessageStatus
    answer: str
    sources: list[RetrievedSource] = Field(default_factory=list)
    usage: Usage | None = None
    latency_ms: int | None = None
    input_required: list[InputRequest] = Field(
        default_factory=list,
        description="Set when `status` is `waiting`: the tool calls that need approval. The run continues afterwards.",
    )


class RunFailureResponse(BaseModel):
    code: str
    message: str
    run_id: UUID
    conversation_id: UUID


def _failure(status_code: int, code: str, message: str, run_id: RunId, conversation_id: ConversationId) -> JSONResponse:
    body = RunFailureResponse(code=code, message=message, run_id=run_id, conversation_id=conversation_id)
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def _blocking_seconds(services: ApplicationServices) -> int:
    return services.system_settings.limits().blocking_timeout_seconds


async def _blocking_answer(
    services: ApplicationServices, api: ApiCaller, run_id: RunId, conversation_id: ConversationId, after: str
) -> ChatMessageResponse | JSONResponse:
    timeout = await run_in_threadpool(_blocking_seconds, services)
    end = await wait_for_end(services, run_id, after, timeout)
    if end is None:
        return _failure(
            status.HTTP_504_GATEWAY_TIMEOUT,
            "blocking_timeout",
            "The answer took too long. Read it later with GET /v1/runs/{run_id}.",
            run_id,
            conversation_id,
        )
    if isinstance(end, RunError):
        return _failure(end.status, end.code, end.message, run_id, conversation_id)
    run = await run_in_threadpool(services.chat.run, api.caller, run_id)
    return ChatMessageResponse(
        run_id=run.run_id,
        conversation_id=run.conversation_id,
        status=run.status,
        answer=run.answer,
        sources=shown_sources(run.sources),
        usage=end.usage if isinstance(end, MessageEnd) else None,
        latency_ms=end.latency_ms if isinstance(end, MessageEnd) else None,
        input_required=end.requests if isinstance(end, InputRequired) else [],
    )


@router.post(
    "/chat/messages",
    response_model=ChatMessageResponse,
    responses={
        **SSE_RESPONSE,
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": RunFailureResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": RunFailureResponse},
    },
)
async def send_chat_message(
    body: ChatMessageRequest, credentials: CredentialsDep, services: ServicesDep
) -> ChatMessageResponse | JSONResponse | EventStreamResponse:
    """Ask a question as the key's caller; `blocking` returns JSON, `streaming` the run's event stream."""
    api: ApiCaller = await run_in_threadpool(
        services.api_admission.admit,
        credentials.secret,
        external_user_id=body.external_user_id,
        user_token=credentials.user_token,
    )
    conversation = (
        LATEST_CONVERSATION
        if body.conversation_id == LATEST_CONVERSATION
        else ConversationId(body.conversation_id)
        if isinstance(body.conversation_id, UUID)
        else None
    )
    started = await run_in_threadpool(
        services.chat.start, api.caller, conversation, body.query, api_key_id=api.api_key_id
    )
    if body.response_mode == "streaming":
        return stream(services, started.run_id, started.read_from)
    return await _blocking_answer(services, api, started.run_id, started.conversation_id, started.read_from)


@router.get("/runs/{run_id}", response_model=RunStateResponse)
async def v1_get_run(
    run_id: UUID,
    api: ApiCallerDep,
    services: ServicesDep,
    response_mode: Annotated[
        Literal["immediate", "blocking"],
        Query(description="`blocking` waits for a run in progress, up to the blocking timeout."),
    ] = "immediate",
) -> RunStateResponse:
    """The run's stored state: the final answer once it has finished, or what it waits for."""
    run = RunId(run_id)
    after = await run_in_threadpool(services.chat.position, run)
    state = await run_in_threadpool(run_state, services, api.caller, run)
    if response_mode == "immediate" or not _goes_on(state):
        return state
    await wait_for_end(services, run, after, await run_in_threadpool(_blocking_seconds, services))
    return await run_in_threadpool(run_state, services, api.caller, run)


def _goes_on(state: RunStateResponse) -> bool:
    """A worker has the run, or is about to: its last request was just decided."""
    working = state.status in (MessageStatus.PENDING, MessageStatus.RUNNING)
    return working or (state.status is MessageStatus.WAITING and not state.input_required)


@router.post("/runs/{run_id}/approvals/{request_id}", response_model=ConfirmationResponse)
def v1_confirm_tool_call(
    run_id: UUID, request_id: UUID, body: ConfirmationRequest, api: ApiCallerDep, services: ServicesDep
) -> ConfirmationResponse:
    """Confirm or cancel a tool call for the end user the run belongs to."""
    return confirm(services, api.caller, run_id, request_id, body)


@router.post("/runs/{run_id}/inputs/{request_id}", response_model=ConfirmationResponse)
def v1_answer_input_request(
    run_id: UUID, request_id: UUID, body: InputAnswerRequest, api: ApiCallerDep, services: ServicesDep
) -> ConfirmationResponse:
    """Answer what the run asks, for the end user the run belongs to."""
    return answer_input(services, api.caller, run_id, request_id, body)


@router.get("/runs/{run_id}/events", response_class=EventStreamResponse, responses=SSE_RESPONSE)
async def v1_resume_events(
    run_id: UUID,
    api: ApiCallerDep,
    services: ServicesDep,
    last_event_id: Annotated[
        str | None, Header(alias=LAST_EVENT_ID_HEADER, max_length=LAST_EVENT_ID_MAX_LENGTH)
    ] = None,
) -> EventStreamResponse:
    """Reconnect to a run's events after `Last-Event-ID` (or from the start)."""
    run = await run_in_threadpool(services.chat.run, api.caller, RunId(run_id))
    return stream(services, run.run_id, last_event_id or START_POSITION)


@router.post("/runs/{run_id}/stop", status_code=status.HTTP_202_ACCEPTED)
def v1_stop_run(run_id: UUID, api: ApiCallerDep, services: ServicesDep) -> None:
    """Ask the worker to stop; the run then ends as `stopped`."""
    services.chat.stop(api.caller, RunId(run_id))


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def v1_list_conversations(
    api: ApiCallerDep, services: ServicesDep, limit: Annotated[int, Query(ge=1, le=MAX_CONVERSATION_LIST_LIMIT)] = 50
) -> list[ConversationSummaryResponse]:
    """The caller's conversations on this deployment, newest activity first."""
    return [
        ConversationSummaryResponse(id=row.id, title=row.title, created_at=row.created_at, updated_at=row.updated_at)
        for row in services.chat.list_conversations(api.caller, limit)
    ]


@router.get("/conversations/{conversation_id}/messages", response_model=ConversationMessagesResponse)
def v1_get_conversation_messages(
    conversation_id: UUID, api: ApiCallerDep, services: ServicesDep
) -> ConversationMessagesResponse:
    """One conversation of the caller, its turns in order."""
    history = services.chat.conversation_history(api.caller, ConversationId(conversation_id))
    summary = history.conversation
    return ConversationMessagesResponse(
        conversation=ConversationSummaryResponse(
            id=summary.id, title=summary.title, created_at=summary.created_at, updated_at=summary.updated_at
        ),
        messages=[
            StoredMessageResponse(
                run_id=msg.run_id,
                query=msg.query,
                answer=msg.answer,
                status=msg.status,
                error_code=msg.error_code,
                sources=shown_sources(msg.sources),
                tool_calls=tool_call_summaries(msg.tool_calls),
                questions=question_summaries(msg.questions),
                created_at=msg.created_at,
            )
            for msg in history.messages
        ],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def v1_delete_conversation(conversation_id: UUID, api: ApiCallerDep, services: ServicesDep) -> None:
    """Delete one conversation of the caller and its messages."""
    services.chat.delete_conversation(api.caller, ConversationId(conversation_id))
