"""Workflows of the workspace: drafts, publishing, versions, and turning them on (spec P4-05, items 1, 2, 10)."""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, Field

from controllers.console.admission import AdminDep
from domain.workflows.collections import FilterSettings
from domain.workflows.nodes import REGISTRY, Definition
from domain.workflows.service_nodes import CredentialUse, FieldKind, Service, ServiceField
from enums.apps import AppUseKind
from enums.workflows import Effect, ListenerStatus, NodeRunStatus, NodeType, RunTrigger, WorkflowRunStatus
from extensions.application_services import ApplicationServices
from extensions.dependencies import ServicesDep
from libs.caller import AdminCaller
from services.workflows.contracts import (
    MAX_DESCRIPTION,
    MAX_NAME,
    DraftSaved,
    TokenUse,
    VersionRecord,
    VersionSummary,
    WorkflowId,
    WorkflowRecord,
    WorkflowSummary,
)
from services.workflows.run_contracts import NodeRun, RunFilter, RunSummary, StartRequest, WorkflowRunId

router = APIRouter(prefix="/console/api/workflows", tags=["workflows"])


class WorkflowInfoBody(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)


class DraftBody(BaseModel):
    expected_draft_updated_at: datetime | None = None
    graph: dict[str, Any] = Field(description='The graph as the canvas holds it: `{"nodes": [...], "edges": [...]}`.')


class EnabledBody(BaseModel):
    enabled: bool


class ProblemResponse(BaseModel):
    code: str
    node: str | None = Field(description="The node's key; null for a problem of the whole graph.")
    setting: str | None = Field(description="The setting or output handle at fault, when there is one.")


class LastRunResponse(BaseModel):
    id: UUID
    status: WorkflowRunStatus
    created_at: datetime


class WorkflowSummaryResponse(BaseModel):
    id: UUID
    name: str
    description: str
    enabled: bool
    published_version: int | None = Field(description="The version triggers run; null until the first publish.")
    updated_at: datetime
    next_run_at: datetime | None = Field(description="When the schedule runs next; null when off or unscheduled.")
    triggers: list[RunTrigger] = Field(description="How runs start, in the published version or else the draft.")
    last_run: LastRunResponse | None = Field(description="The newest run that was not a test; only in the list.")


class ServiceFieldResponse(BaseModel):
    name: str
    kind: FieldKind
    required: bool
    default: Any = None
    choices: list[str]
    low: float | None
    high: float | None
    shown: dict[str, list[Any]] = Field(description="Counts only while each named field has one of these values.")
    lookup: str | None = Field(description="Ask `/workflow-services/{service}/choices/{lookup}` for values.")
    lookup_by: list[str] = Field(description="Send the values of these settings as `by`.")
    advanced: bool
    columns: list["ServiceFieldResponse"] = Field(description="The form of one row, for `rows`.")


class ServiceOperationResponse(BaseModel):
    name: str
    effect: Effect
    rows_when: dict[str, list[Any]] | None = Field(description="Needs `source` while the fields have these values.")
    asks: bool = Field(description="Waits for a person's answer. Takes no `source`.")
    fields: list[ServiceFieldResponse]


class ServiceResponse(BaseModel):
    credential: CredentialUse
    hosts: list[str] = Field(description="What the credential must allow.")
    operations: list[ServiceOperationResponse]


class NodeDefinitionResponse(BaseModel):
    type: NodeType
    version: int
    group: str
    aliases: list[str]
    icon: str
    label: str
    mode: str
    form: str
    outputs: list[str]
    collection_fields: list[str]
    input_ports: list[str]
    output_ports: list[str]
    effect: Effect = Field(description="With default settings; some nodes change it by their settings.")
    costly: bool
    can_fail: bool = Field(description="Has the error branch, and retry when `can_retry`.")
    can_retry: bool
    container: bool = Field(description="Other nodes may sit inside it, naming it as their `parent`.")
    summary: list[str] = Field(description="Settings the canvas card shows, most important first.")
    testable: bool
    pinnable: bool
    settings_schema: dict[str, Any]
    operators: dict[str, list[str]]
    service: ServiceResponse | None = Field(description="What a step for one outside service can do.")


def _field(field: ServiceField) -> ServiceFieldResponse:
    return ServiceFieldResponse(
        name=field.name,
        kind=field.kind,
        required=field.required,
        default=field.default,
        choices=list(field.choices),
        low=field.low,
        high=field.high,
        shown={name: list(values) for name, values in field.shown.items()},
        lookup=field.lookup,
        lookup_by=list(field.lookup_by),
        advanced=field.advanced,
        columns=[_field(column) for column in field.columns],
    )


def _service(service: Service) -> ServiceResponse:
    return ServiceResponse(
        credential=service.credential,
        hosts=list(service.hosts),
        operations=[
            ServiceOperationResponse(
                name=op.name,
                effect=op.effect,
                rows_when=None if op.rows_when is None else {k: list(v) for k, v in op.rows_when.items()},
                asks=op.asks,
                fields=[_field(f) for f in op.fields],
            )
            for op in service.operations
        ],
    )


def _definition(spec: Definition) -> NodeDefinitionResponse:
    kind = spec.kind
    return NodeDefinitionResponse(
        type=kind,
        version=spec.version,
        group=spec.group,
        aliases=list(spec.aliases),
        icon=kind.value,
        label=f"workflows.nodes.{kind.value}",
        mode=spec.mode,
        form=spec.form,
        outputs=sorted(spec.outputs),
        input_ports=list(spec.input_ports),
        output_ports=[*spec.ports, *(["error"] if spec.can_fail else [])],
        collection_fields=list(spec.collection_fields),
        effect=spec.effect_of({}),
        costly=spec.costly,
        can_fail=spec.can_fail,
        can_retry=spec.can_fail and spec.can_retry,
        container=spec.container,
        summary=list(spec.summary),
        testable=True,
        pinnable=kind is not NodeType.ASK,
        settings_schema=spec.schema,
        operators=spec.operators,
        service=None if spec.service is None else _service(spec.service),
    )


class WorkflowResponse(WorkflowSummaryResponse):
    catalog: list[NodeDefinitionResponse]
    draft: dict[str, Any]
    draft_updated_at: datetime


class DraftSavedResponse(BaseModel):
    updated_at: datetime
    problems: list[ProblemResponse] = Field(description="What would block publishing; the draft is saved anyway.")


class VersionSummaryResponse(BaseModel):
    version: int
    published_by: UUID | None
    published_at: datetime


class VersionResponse(VersionSummaryResponse):
    graph: dict[str, Any]


def _summary(summary: WorkflowSummary) -> WorkflowSummaryResponse:
    last = summary.last_run
    return WorkflowSummaryResponse(
        id=summary.id,
        name=summary.name,
        description=summary.description,
        enabled=summary.enabled,
        published_version=summary.published_version,
        updated_at=summary.updated_at,
        next_run_at=summary.next_run_at,
        triggers=list(summary.triggers),
        last_run=LastRunResponse(id=last.id, status=last.status, created_at=last.created_at) if last else None,
    )


def _workflow(record: WorkflowRecord) -> WorkflowResponse:
    return WorkflowResponse(
        **_summary(record.summary).model_dump(),
        catalog=[_definition(spec) for spec in REGISTRY.values()],
        draft=dict(record.draft),
        draft_updated_at=record.draft_updated_at,
    )


def _version_summary(summary: VersionSummary) -> VersionSummaryResponse:
    return VersionSummaryResponse(
        version=summary.version, published_by=summary.published_by, published_at=summary.published_at
    )


def _version(record: VersionRecord) -> VersionResponse:
    return VersionResponse(**_version_summary(record.summary).model_dump(), graph=dict(record.graph))


def _saved(saved: DraftSaved) -> DraftSavedResponse:
    return DraftSavedResponse(
        updated_at=saved.updated_at,
        problems=[ProblemResponse(code=p.code, node=p.node, setting=p.setting) for p in saved.problems],
    )


class WorkflowUseResponse(BaseModel):
    kind: AppUseKind
    id: UUID
    name: str


class FilterPreviewBody(BaseModel):
    settings: FilterSettings
    sample: dict[str, Any]
    linked: bool = False


@router.post("/preview/filter")
def preview_workflow_filter(body: FilterPreviewBody, caller: AdminDep, services: ServicesDep) -> dict[str, Any]:
    """Apply the worker's pure transform to a supplied upstream output without executing a workflow."""
    return services.workflow_runs.preview_filter(caller, body.settings, body.sample, body.linked)


@router.get("", response_model=list[WorkflowSummaryResponse])
def list_workflows(caller: AdminDep, services: ServicesDep) -> list[WorkflowSummaryResponse]:
    """The workspace's workflows, by name."""
    return [_summary(item) for item in services.workflows.all(caller)]


@router.post("", response_model=WorkflowResponse, status_code=status.HTTP_201_CREATED)
def create_workflow(body: WorkflowInfoBody, caller: AdminDep, services: ServicesDep) -> WorkflowResponse:
    """A new workflow, off, whose draft is empty."""
    return _workflow(services.workflows.create(caller, body.name, body.description))


@router.get("/{workflow_id}", response_model=WorkflowResponse)
def get_workflow(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> WorkflowResponse:
    return _workflow(services.workflows.get(caller, WorkflowId(workflow_id)))


@router.put("/{workflow_id}", response_model=WorkflowResponse)
def rename_workflow(
    workflow_id: UUID, body: WorkflowInfoBody, caller: AdminDep, services: ServicesDep
) -> WorkflowResponse:
    return _workflow(services.workflows.rename(caller, WorkflowId(workflow_id), body.name, body.description))


@router.get("/{workflow_id}/uses", response_model=list[WorkflowUseResponse])
def list_workflow_uses(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[WorkflowUseResponse]:
    """The agents and other workflows that call this one, which keep it from being deleted. While it is off, agents
    cannot start it; workflows that run it as a step still do."""
    uses = services.workflows.uses(caller, WorkflowId(workflow_id))
    return [WorkflowUseResponse(kind=u.kind, id=u.id, name=u.name) for u in uses]


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Delete the workflow with its versions. Refused with `workflow_in_use` (and what uses it in `used_by`)."""
    services.workflow_bots.delete_workflow(caller, WorkflowId(workflow_id))


@router.put("/{workflow_id}/draft", response_model=DraftSavedResponse)
def save_workflow_draft(
    workflow_id: UUID, body: DraftBody, caller: AdminDep, services: ServicesDep
) -> DraftSavedResponse:
    """Save edits. Return 409 draft_conflict on a stale revision or 422 invalid_graph for malformed graphs."""
    return _saved(
        services.workflows.save_draft(caller, WorkflowId(workflow_id), body.graph, body.expected_draft_updated_at)
    )


@router.post("/{workflow_id}/publish", response_model=VersionSummaryResponse, status_code=status.HTTP_201_CREATED)
def publish_workflow(
    workflow_id: UUID, caller: AdminDep, services: ServicesDep, expected_draft_updated_at: datetime | None = None
) -> VersionSummaryResponse:
    """Publish the draft as the next version. `422 invalid_workflow` lists every problem in `problems`."""
    return _version_summary(services.workflows.publish(caller, WorkflowId(workflow_id), expected_draft_updated_at))


@router.get("/{workflow_id}/versions", response_model=list[VersionSummaryResponse])
def list_workflow_versions(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[VersionSummaryResponse]:
    """Published versions, newest first."""
    return [_version_summary(item) for item in services.workflows.versions(caller, WorkflowId(workflow_id))]


@router.get("/{workflow_id}/versions/{version}", response_model=VersionResponse)
def get_workflow_version(workflow_id: UUID, version: int, caller: AdminDep, services: ServicesDep) -> VersionResponse:
    return _version(services.workflows.version(caller, WorkflowId(workflow_id), version))


@router.post("/{workflow_id}/versions/{version}/restore", response_model=WorkflowResponse)
def restore_workflow_version(
    workflow_id: UUID, version: int, caller: AdminDep, services: ServicesDep
) -> WorkflowResponse:
    """Copy a published version back to the draft."""
    return _workflow(services.workflows.restore(caller, WorkflowId(workflow_id), version))


@router.put("/{workflow_id}/enabled", response_model=WorkflowResponse)
def set_workflow_enabled(
    workflow_id: UUID, body: EnabledBody, caller: AdminDep, services: ServicesDep
) -> WorkflowResponse:
    """Turn the workflow on or off. `422 workflow_not_published` when it has no published version."""
    return _workflow(services.workflows.set_enabled(caller, WorkflowId(workflow_id), body.enabled))


class WorkflowRunBody(BaseModel):
    inputs: dict[str, Any] = Field(default_factory=dict, description="Values for the Start node's input fields.")
    body: dict[str, Any] | None = Field(default=None, description="A sample webhook body, for a test run.")
    test: bool = Field(default=False, description="Run the draft instead of the published version.")


class WorkflowRunStartedResponse(BaseModel):
    run_id: UUID


class RunsQuery(BaseModel):
    status: WorkflowRunStatus | None = None
    trigger: RunTrigger | None = None
    error_code: str | None = None
    since: AwareDatetime | None = Field(default=None, description="Only runs created at or after this time.")
    limit: int = 50


class WorkflowRunSummaryResponse(BaseModel):
    id: UUID
    workflow_id: UUID
    version: int | None = Field(description="Null for a test run of the draft.")
    trigger: RunTrigger
    status: WorkflowRunStatus
    started_by: UUID | None
    created_at: datetime
    finished_at: datetime | None
    working_ms: int
    error_code: str | None
    input_tokens: int = Field(description="Of all its steps.")
    output_tokens: int


class WorkflowNodeRunResponse(BaseModel):
    key: str
    status: NodeRunStatus
    ports: dict[str, dict[str, Any]]
    handle: str | None
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    error_code: str | None
    error_message: str | None
    attempts: int
    started_at: datetime | None
    finished_at: datetime | None
    input_tokens: int
    output_tokens: int


class AgentCallResponse(BaseModel):
    agent_id: UUID
    agent_name: str = Field(description="The agent's name when it called.")
    chat_agent_id: UUID | None = Field(default=None, description="The agent whose conversation this is.")
    conversation_id: UUID | None = Field(default=None, description="Null when admins cannot open the chat.")


class WorkflowRunResponse(WorkflowRunSummaryResponse):
    graph: dict[str, Any] = Field(description="The graph this run started with.")
    start: dict[str, Any]
    outputs: dict[str, Any]
    error_message: str | None
    stop_requested: bool
    origins: dict[str, dict[str, str]]
    called_by: AgentCallResponse | None = Field(description="The agent that started this run; null for other runs.")
    nodes: list[WorkflowNodeRunResponse]


def _run_summary(summary: RunSummary) -> WorkflowRunSummaryResponse:
    return WorkflowRunSummaryResponse(
        id=summary.id,
        workflow_id=summary.workflow_id,
        version=summary.version,
        trigger=summary.trigger,
        status=summary.status,
        started_by=summary.started_by,
        created_at=summary.created_at,
        finished_at=summary.finished_at,
        working_ms=summary.working_ms,
        error_code=summary.error_code,
        input_tokens=summary.input_tokens,
        output_tokens=summary.output_tokens,
    )


def _node_run(node: NodeRun) -> WorkflowNodeRunResponse:
    return WorkflowNodeRunResponse(
        key=node.key,
        status=node.status,
        handle=node.handle,
        ports={key: dict(value) for key, value in node.ports.items()},
        inputs=dict(node.inputs),
        outputs=dict(node.outputs),
        error_code=node.error_code,
        error_message=node.error_message,
        attempts=node.attempts,
        started_at=node.started_at,
        finished_at=node.finished_at,
        input_tokens=node.input_tokens,
        output_tokens=node.output_tokens,
    )


@router.post("/{workflow_id}/runs", response_model=WorkflowRunStartedResponse, status_code=status.HTTP_202_ACCEPTED)
def start_workflow_run(
    workflow_id: UUID, body: WorkflowRunBody, caller: AdminDep, services: ServicesDep
) -> WorkflowRunStartedResponse:
    """Queue a run of the published version, or of the draft with `test`. `422 invalid_inputs` when the inputs do
    not match the Start fields, `429 too_many_runs` when many runs already wait."""
    request = StartRequest(inputs=body.inputs, body=body.body, test=body.test)
    return WorkflowRunStartedResponse(run_id=services.workflow_runs.start(caller, WorkflowId(workflow_id), request))


@router.get("/{workflow_id}/runs", response_model=list[WorkflowRunSummaryResponse])
def list_workflow_runs(
    workflow_id: UUID, query: Annotated[RunsQuery, Query()], caller: AdminDep, services: ServicesDep
) -> list[WorkflowRunSummaryResponse]:
    """Runs of the workflow, newest first. A `skipped` run is a scheduled time that started nothing."""
    wanted = RunFilter(status=query.status, trigger=query.trigger, error_code=query.error_code, since=query.since)
    runs = services.workflow_runs.recent(caller, WorkflowId(workflow_id), wanted, query.limit)
    return [_run_summary(run) for run in runs]


@router.get("/runs/{run_id}", response_model=WorkflowRunResponse)
def get_workflow_run(run_id: UUID, caller: AdminDep, services: ServicesDep) -> WorkflowRunResponse:
    """A run with the graph it ran and each node's inputs, outputs, and state."""
    run, nodes = services.workflow_runs.get(caller, WorkflowRunId(run_id))
    return WorkflowRunResponse(
        **_run_summary(run.summary).model_dump(),
        graph=dict(run.graph),
        start=dict(run.start),
        outputs=dict(run.outputs),
        error_message=run.error_message,
        stop_requested=run.stop_requested,
        origins=run.execution.get("origins", {}),
        called_by=AgentCallResponse(**origin) if (origin := run.execution.get("origin")) else None,
        nodes=[_node_run(node) for node in nodes],
    )


class WorkflowNodeStateResponse(BaseModel):
    key: str
    status: NodeRunStatus
    handle: str | None
    items: dict[str, int] = Field(description="Items that left each output port.")
    attempts: int
    error_code: str | None
    started_at: datetime | None
    finished_at: datetime | None


class WorkflowRunStateResponse(BaseModel):
    status: WorkflowRunStatus
    error_code: str | None
    finished_at: datetime | None
    nodes: list[WorkflowNodeStateResponse]


@router.get("/runs/{run_id}/state", response_model=WorkflowRunStateResponse)
def get_workflow_run_state(run_id: UUID, caller: AdminDep, services: ServicesDep) -> WorkflowRunStateResponse:
    """How far a run is, without the data of its nodes: poll this while the run is open."""
    summary, nodes = services.workflow_runs.state(caller, WorkflowRunId(run_id))
    return WorkflowRunStateResponse(
        status=summary.status,
        error_code=summary.error_code,
        finished_at=summary.finished_at,
        nodes=[
            WorkflowNodeStateResponse(
                key=node.key,
                status=node.status,
                handle=node.handle,
                items=dict(node.items),
                attempts=node.attempts,
                error_code=node.error_code,
                started_at=node.started_at,
                finished_at=node.finished_at,
            )
            for node in nodes
        ],
    )


@router.get("/runs/{run_id}/nodes/{key}", response_model=WorkflowNodeRunResponse)
def get_workflow_node_run(run_id: UUID, key: str, caller: AdminDep, services: ServicesDep) -> WorkflowNodeRunResponse:
    """One node of a run with its inputs and outputs. `404` also while the run has not reached it."""
    return _node_run(services.workflow_runs.node(caller, WorkflowRunId(run_id), key))


@router.post("/runs/{run_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
def stop_workflow_run(run_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Stop a run: at once when still queued, otherwise after the node that is running."""
    services.workflow_runs.stop(caller, WorkflowRunId(run_id))


class WebhookResponse(BaseModel):
    path: str
    url: str | None = Field(description="The full address; null until `PUBLIC_URL` is set.")


def _address(
    services: ApplicationServices, caller: AdminCaller, workflow_id: UUID, use: TokenUse, rotate: bool = False
) -> WebhookResponse:
    address = services.workflows.address(caller, WorkflowId(workflow_id), use, rotate)
    return WebhookResponse(path=address.path, url=address.url)


@router.get("/{workflow_id}/webhook", response_model=WebhookResponse)
def get_workflow_webhook(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> WebhookResponse:
    """The address that starts the workflow with a POST, made on first use. Anyone with it can start runs."""
    return _address(services, caller, workflow_id, "webhook")


@router.post("/{workflow_id}/webhook/rotate", response_model=WebhookResponse)
def rotate_workflow_webhook(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> WebhookResponse:
    """A new address; the old one stops working at once."""
    return _address(services, caller, workflow_id, "webhook", rotate=True)


@router.get("/{workflow_id}/form", response_model=WebhookResponse)
def get_workflow_form_address(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> WebhookResponse:
    """The page with the workflow's form, made on first use. Anyone with it can start runs."""
    return _address(services, caller, workflow_id, "form")


@router.post("/{workflow_id}/form/rotate", response_model=WebhookResponse)
def rotate_workflow_form_address(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> WebhookResponse:
    """A new address; the old one stops working at once."""
    return _address(services, caller, workflow_id, "form", rotate=True)


class ListenerResponse(BaseModel):
    status: ListenerStatus = Field(description="`off` while nothing listens, also for up to a minute after a change.")
    since: datetime | None
    code: str | None = Field(description="Why it is not connected.")
    detail: str | None
    skipped: int = Field(description="Events that started no run: not JSON, or above the limits.")


@router.get("/{workflow_id}/listener", response_model=ListenerResponse)
def get_workflow_listener(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> ListenerResponse:
    """How the connection to the stream of events that starts the workflow is."""
    state = services.workflow_listeners.state(caller, WorkflowId(workflow_id))
    return ListenerResponse(**asdict(state))


requests_router = APIRouter(prefix="/console/api/workflow-requests", tags=["workflows"])


class WorkflowRequestResponse(BaseModel):
    id: UUID
    workflow_id: UUID
    workflow_name: str
    run_id: UUID
    node_key: str
    kind: str = Field(description="`approval`, `confirm`, `choose`, `form`, or `tool` (a tool step to approve).")
    message: str
    details: dict[str, Any] = Field(description="Options, form fields, or the tool and its arguments.")
    created_at: datetime
    expires_at: datetime


class WorkflowAnswerBody(BaseModel):
    action: Literal["accept", "decline"]
    content: dict[str, Any] | None = Field(
        default=None, description='For a choice `{"choice": [id]}`; for a form, its values.'
    )


@requests_router.get("", response_model=list[WorkflowRequestResponse])
def list_workflow_requests(caller: AdminDep, services: ServicesDep) -> list[WorkflowRequestResponse]:
    """What running workflows ask owners and admins, oldest first."""
    return [
        WorkflowRequestResponse(
            id=item.id,
            workflow_id=item.workflow_id,
            workflow_name=item.workflow_name,
            run_id=item.run_id,
            node_key=item.node_key,
            kind=item.kind,
            message=item.message,
            details=dict(item.details),
            created_at=item.created_at,
            expires_at=item.expires_at,
        )
        for item in services.workflow_requests.open(caller)
    ]


@requests_router.post("/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def answer_workflow_request(
    request_id: UUID, body: WorkflowAnswerBody, caller: AdminDep, services: ServicesDep
) -> None:
    """Accept (with the answer a question needs) or decline; the run goes on. `409 already_decided` when someone
    answered first, `422 invalid_answer` when the answer does not fit."""
    services.workflow_requests.answer(caller, request_id, body.action == "accept", body.content)
