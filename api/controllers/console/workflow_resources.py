"""Admin-only workflow data, portable drafts and authenticated file downloads."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from controllers.body_limits import UPLOAD_BODY_BYTES
from controllers.console.admission import AdminDep
from domain.workflows.resource_nodes import TableSchema
from enums.workflows import NodeType
from extensions.dependencies import ServicesDep
from services.workflows.contracts import WorkflowId
from services.workflows.packages import Package, PackageError, Preview, Receipt
from services.workflows.resources import ClaimInfo, FileRef, MarkInfo, TableInfo
from services.workflows.run_contracts import NodeFailedError
from services.workflows.service_steps import ChoiceQuery, choices

router = APIRouter(prefix="/console/api/workflow-resources", tags=["workflows"])


@contextmanager
def _errors() -> Generator[None]:
    try:
        yield
    except PackageError as error:
        raise HTTPException(status_code=422, detail={"code": error.code, "path": error.path}) from error
    except NodeFailedError as error:
        raise HTTPException(status_code=422, detail={"code": error.code}) from error


class ImportConfirmation(BaseModel):
    package: dict[str, Any]
    preview_id: str
    request_id: UUID
    mapping: dict[str, str]


@router.get("/packages/{workflow_id}")
def export_workflow_package(
    workflow_id: UUID, caller: AdminDep, services: ServicesDep, version: int | None = None
) -> Package:
    with _errors():
        return services.workflow_packages.export(caller, WorkflowId(workflow_id), version)


@router.post("/preview")
def preview_workflow_package(body: dict[str, Any], caller: AdminDep, services: ServicesDep) -> Preview:
    with _errors():
        return services.workflow_packages.inspect(caller, body, {})[1]


@router.post("/import")
def import_workflow_package(body: ImportConfirmation, caller: AdminDep, services: ServicesDep) -> UUID:
    with _errors():
        receipt = Receipt(request_id=body.request_id, digest=body.preview_id)
        return services.workflow_packages.confirm(caller, body.package, receipt, body.mapping)


@router.get("/tables")
def list_workflow_tables(caller: AdminDep, services: ServicesDep) -> list[TableInfo]:
    return services.workflow_resources.store.tables(caller.workspace_id)


@router.post("/tables")
def create_workflow_table(body: TableSchema, caller: AdminDep, services: ServicesDep) -> TableInfo:
    with _errors():
        return services.workflow_resources.store.create(caller.workspace_id, body)


@router.get("/claims/{workflow_id}")
def list_workflow_claims(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[ClaimInfo]:
    return services.workflow_resources.store.claims(caller.workspace_id, workflow_id)


@router.delete("/claims/{workflow_id}/{claim_id}", status_code=204)
def release_workflow_claim(workflow_id: UUID, claim_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    services.workflow_resources.store.release(caller.workspace_id, workflow_id, claim_id)


@router.get("/marks/{workflow_id}")
def list_workflow_marks(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[MarkInfo]:
    return services.workflow_resources.store.marks(caller.workspace_id, workflow_id)


@router.delete("/marks/{workflow_id}/{node}", status_code=204)
def forget_workflow_mark(workflow_id: UUID, node: str, caller: AdminDep, services: ServicesDep) -> None:
    with _errors():
        services.workflow_resources.store.forget_mark(caller.workspace_id, workflow_id, node)


@router.post("/files", max_body_size=UPLOAD_BODY_BYTES)
def upload_workflow_file(file: UploadFile, caller: AdminDep, services: ServicesDep) -> FileRef:
    limit = services.files.limits_for(caller).max_file_bytes
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413)
    with _errors():
        return services.workflow_resources.save(caller.workspace_id, None, file.filename or "", data)


@router.get("/files/{file_id}/info")
def get_workflow_file(file_id: UUID, caller: AdminDep, services: ServicesDep) -> FileRef:
    with _errors():
        return services.workflow_resources.store.file(caller.workspace_id, file_id)


@router.get(
    "/files/{file_id}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}},
)
def download_workflow_file(file_id: UUID, caller: AdminDep, services: ServicesDep) -> Response:
    with _errors():
        ref, data = services.workflow_resources.read(caller.workspace_id, file_id)
        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(ref.name, safe='')}",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
            },
        )


services_router = APIRouter(prefix="/console/api/workflow-services", tags=["workflows"])


BY = "The values of the settings in the field's `lookup_by`, in order."


class ServiceChoiceResponse(BaseModel):
    value: str
    label: str


@services_router.get("/{service}/choices/{lookup}")
def list_service_choices(  # noqa: PLR0913 - path and query parameters
    service: NodeType,
    lookup: str,
    caller: AdminDep,
    services: ServicesDep,
    q: Annotated[str, Query(max_length=200)] = "",
    by: Annotated[list[Annotated[str, Field(max_length=500)]] | None, Query(max_length=5, description=BY)] = None,
    credential_id: UUID | None = None,
) -> list[ServiceChoiceResponse]:
    """What a field of a service step offers, asked from the service with the step's credential."""
    query = ChoiceQuery(q, tuple(by or ()), credential_id)
    try:
        found = choices(services.workflow_resources, caller.workspace_id, service, lookup, query)
    except NodeFailedError as error:
        detail = {"code": error.code, "message": error.message}
        raise HTTPException(status_code=422, detail=detail) from error
    return [ServiceChoiceResponse(value=value, label=label) for value, label in found]
