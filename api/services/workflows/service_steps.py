"""Run the steps of outside services (spec W11-01)."""

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from typing import Any
from uuid import UUID

from domain.workflows.collections import Binding, CollectionContext, CollectionError
from domain.workflows.rows import Output, Rows
from domain.workflows.service_catalog import SERVICES
from domain.workflows.service_nodes import InvalidValueError, Service, fields_of, values_for
from enums.workflows import Effect, NodeType, WorkflowRequestStatus
from libs.caller import WorkspaceId
from services.http_credentials.contracts import HttpAuth, HttpCredentialId, HttpCredentialNotFoundError
from services.workflows.asking import wait_for
from services.workflows.file_operations import read_file
from services.workflows.integrations import INTEGRATIONS
from services.workflows.integrations.base import Api, Call, Choice, Integration, Row
from services.workflows.resource_steps import once
from services.workflows.resources import ResourceHttp, WorkflowResources
from services.workflows.run_contracts import ASKS_BY_MAIL, NewRequest, NodeFailedError, NodeResult, NodeWaitingError
from services.workflows.step_contracts import Step, StepTools
from services.workflows.transform_steps import source_rows

MAX_CHOICES = 100


@dataclass(frozen=True, slots=True)
class ChoiceQuery:
    text: str = ""
    by: tuple[str, ...] = ()
    credential_id: UUID | None = None


def execute_service(step: Step, deps: StepTools) -> NodeResult:
    service = SERVICES[step.kind]
    out = Output(CollectionContext(str(step.run_id), deps.limits.max_body_bytes), step.node_key)
    try:
        return _execute(step, deps, service, out)
    except NodeFailedError as error:
        if service.effect(step.settings) is not Effect.WRITE:
            raise
        raise once(error, len(out.rows)) from error
    except CollectionError as error:
        raise NodeFailedError(error.code, str(error)) from error
    except InvalidValueError as error:
        raise NodeFailedError("invalid_value", str(error)) from error
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise NodeFailedError("unexpected_answer", "The service answered in a form this step does not know.") from error


def _execute(step: Step, deps: StepTools, service: Service, out: Output) -> NodeResult:
    resources, operation = deps.resources, service.operation(step.settings)
    if resources is None or operation is None:
        raise NodeFailedError("resources_unavailable")
    integration = INTEGRATIONS[step.kind]
    source = step.settings.get("source")
    rows: Rows = source_rows(step, Binding.model_validate(source), out.context) if source else []
    fields = fields_of(operation, step.settings)
    api = _api(resources.http, integration, _auth(step.workspace_id, resources, step.settings.get("credential_id")))
    every = [values_for(fields, step.settings, {**step.scope, "item": row["json"]}) for row in rows]
    if not source:
        every = [values_for(fields, step.settings, step.scope)]

    def save(name: str, data: bytes) -> Row:
        return resources.save(step.workspace_id, step.run_id, name, data).model_dump(mode="json")

    def read(row: Row) -> tuple[str, bytes]:
        return read_file(step, resources, row)

    if operation.asks:
        send = partial(integration.asks[operation.name], Call(api, every[0], save, read))
        out.emit(_answer(step, deps, send, every[0]), [])
        return NodeResult({"items": out.rows, "count": 1}, "out")
    run = integration.operations[operation.name]
    if operation.name in integration.at_once:
        if every:
            _emit(out, run(Call(api, every[0], save, read, every, [row["json"] for row in rows])), rows)
    else:
        for index, values in enumerate(every):
            _emit(out, run(Call(api, values, save, read)), rows[index : index + 1])
    result = {"items": out.rows, "count": len(out.rows)}
    out.context.check(result)
    return NodeResult(result, "out")


NO_ANSWER: Mapping[str, Any] = {"approved": None, "text": None, "form": None, "answered_at": None}


def _answer(step: Step, deps: StepTools, send: Callable[[str], Row], values: Mapping[str, Any]) -> Row:
    """Send the question once, then wait until someone answers on its page (spec W11-08)."""
    if deps.requests is None or deps.answer_link is None:
        raise NodeFailedError("ask_unavailable")
    if question := step.earlier.get("request_id"):
        state = deps.requests.state(UUID(str(question)))
        if state.status == WorkflowRequestStatus.PENDING:
            raise NodeWaitingError(UUID(str(question)), step.earlier)
        if state.status != WorkflowRequestStatus.ANSWERED:
            raise NodeFailedError("no_answer", "Nobody answered in time.", retryable=False)
        return {**step.earlier["sent"], **NO_ANSWER, **(state.answer or {})}
    link = deps.answer_link(step.reserved_id)
    if link is None:
        raise NodeFailedError(
            "public_url_missing", "The answer page needs a public address: set PUBLIC_URL.", retryable=False
        )
    shown = {
        "answer_type": values["answer_type"],
        "approval": values.get("approval"),
        "form": values.get("form"),
        "title": values.get("page_title") or values.get("subject"),
        "text": values.get("page_text"),
        "submit_label": values.get("submit_label"),
        "css": values.get("page_css"),
    }
    sent = send(link)
    asked = NewRequest(
        id=step.reserved_id,
        run_id=step.run_id,
        node_key=step.key,
        kind=ASKS_BY_MAIL,
        message=str(values["body"]),
        details={name: value for name, value in shown.items() if value is not None},
        expires_at=deps.clock() + timedelta(hours=float(values["wait_hours"])),
    )
    wait_for(step, deps, asked, {"sent": sent})


def _emit(out: Output, found: Iterable[Any], parents: Rows) -> None:
    for position, data in enumerate(found):
        out.emit(data if isinstance(data, dict) else {"value": data}, parents, position)


def _api(http: ResourceHttp, integration: Integration, auth: HttpAuth | None) -> Api:
    return Api(http, integration.base, auth, integration.headers)


def _auth(workspace_id: WorkspaceId, resources: WorkflowResources, credential: Any) -> HttpAuth | None:
    if not credential:
        return None
    try:
        return resources.credentials.auth(workspace_id, HttpCredentialId(UUID(str(credential))))
    except HttpCredentialNotFoundError as error:
        raise NodeFailedError(
            "credential_missing", "The credential of this step was deleted. Choose another one.", retryable=False
        ) from error


def lookup_options(  # noqa: PLR0913 - which list, asked how, and of what
    kind: NodeType, lookup: str, http: ResourceHttp, auth: HttpAuth | None, text: str, by: Sequence[str] = ()
) -> list[Choice]:
    """What a field offers, for the editor. Raises `NodeFailedError`."""
    integration = INTEGRATIONS.get(kind)
    find = integration.lookups.get(lookup) if integration else None
    if integration is None or find is None:
        raise NodeFailedError("unknown_lookup")
    try:
        return list(_limited(find(_api(http, integration, auth), text.strip(), [value.strip() for value in by])))
    except (KeyError, TypeError, ValueError) as error:
        raise NodeFailedError("unexpected_answer") from error


def choices(
    resources: WorkflowResources, workspace_id: WorkspaceId, kind: NodeType, lookup: str, query: ChoiceQuery
) -> list[Choice]:
    """`lookup_options` with a saved credential. Raises `NodeFailedError`."""
    auth = _auth(workspace_id, resources, query.credential_id)
    return lookup_options(kind, lookup, resources.http, auth, query.text, query.by)


def _limited(choices: Iterable[Choice]) -> Iterator[Choice]:
    for number, choice in enumerate(choices):
        if number >= MAX_CHOICES:
            return
        yield choice


SERVICE_RUNNERS: Mapping[tuple[NodeType, int], Any] = {(kind, 1): execute_service for kind in SERVICES}
