"""Run the steps of outside services (spec W11-01)."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from domain.workflows.collections import Binding, CollectionContext, CollectionError
from domain.workflows.rows import Output, Rows
from domain.workflows.service_catalog import SERVICES
from domain.workflows.service_nodes import InvalidValueError, Service, fields_of, values_for
from enums.workflows import Effect, NodeType
from libs.caller import WorkspaceId
from services.http_credentials.contracts import HttpAuth, HttpCredentialId, HttpCredentialNotFoundError
from services.workflows.file_operations import read_file
from services.workflows.integrations import INTEGRATIONS
from services.workflows.integrations.base import Api, Call, Choice, Integration, Row
from services.workflows.resource_steps import once
from services.workflows.resources import ResourceHttp, WorkflowResources
from services.workflows.run_contracts import NodeFailedError, NodeResult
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
