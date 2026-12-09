"""Custom tools: OpenAPI imports and HTTP tools (spec P3-04, items 1-8)."""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, model_validator

from controllers.console.admission import AdminDep
from enums.tools import ApiAuthType, ParameterLocation
from extensions.dependencies import ServicesDep
from services.tools.custom import DocumentSource, SaveHttpTool, SaveImport, StoredSecrets, tool_names
from services.tools.custom_contracts import (
    ApiAuth,
    HttpToolForm,
    HttpToolParameter,
    ImportPreview,
    Operation,
    OperationDiff,
    ToolImportId,
    ToolImportRecord,
)

router = APIRouter(prefix="/console/api", tags=["tools"])

MAX_DOCUMENT_CHARS = 5 * 1024 * 1024
"""A transport bound; the admin's own limit (`TOOL_IMPORT_MAX_DOCUMENT_BYTES`) is checked by the service."""


class AuthRequest(BaseModel):
    type: ApiAuthType = ApiAuthType.NONE
    location: ParameterLocation | None = Field(default=None, description="For api_key: header or query.")
    name: str = Field(default="", max_length=200, description="For api_key: the header or query parameter name.")
    value: str = Field(
        default="", max_length=4000, description="Key, token, or password. Send the masked value back to keep it."
    )
    username: str = Field(default="", max_length=200, description="For basic.")

    def to_auth(self) -> ApiAuth:
        return ApiAuth(type=self.type, location=self.location, name=self.name, value=self.value, username=self.username)


class AuthResponse(BaseModel):
    type: ApiAuthType
    location: ParameterLocation | None
    name: str
    value: str = Field(description="Masked.")
    username: str


class DocumentRequest(BaseModel):
    document: str | None = Field(default=None, max_length=MAX_DOCUMENT_CHARS, description="JSON or YAML text.")
    url: str | None = Field(default=None, max_length=2000, description="Fetched through the guarded client.")

    @model_validator(mode="after")
    def _one_source(self) -> "DocumentRequest":
        if bool(self.document) == bool(self.url):
            raise ValueError("Give either the document or a URL.")
        return self

    def source(self) -> DocumentSource:
        return DocumentSource(text=self.document, url=self.url)


class ImportPreviewRequest(DocumentRequest):
    name: str = Field(min_length=1, max_length=100)


class SaveImportRequest(ImportPreviewRequest):
    server_url: str = Field(min_length=1, max_length=2000)
    operations: list[str] = Field(min_length=1, description="Operation ids to keep as tools.")
    auth: AuthRequest | None = Field(default=None, description="Omit to keep the stored auth (or none).")


class HintsResponse(BaseModel):
    read_only: bool
    destructive: bool


class OperationResponse(BaseModel):
    operation_id: str
    tool_name: str | None
    method: str
    path: str
    description: str
    parameters: dict[str, Any]
    hints: HintsResponse


class ImportPreviewResponse(BaseModel):
    title: str
    description: str
    server_url: str | None
    operations: list[OperationResponse]
    warnings: list[str]


class OperationDiffResponse(BaseModel):
    added: list[OperationResponse]
    changed: list[OperationResponse]
    removed: list[str]
    unchanged: list[OperationResponse]


class ToolImportResponse(BaseModel):
    id: UUID
    source: Literal["openapi", "http"]
    name: str
    identifier: str
    server_url: str
    operations: list[OperationResponse]
    http_form: dict[str, Any] | None


class ToolImportDetailResponse(ToolImportResponse):
    auth: AuthResponse
    headers: dict[str, str] = Field(description="An HTTP tool's fixed headers, masked.")


class HttpToolParameterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    type: Literal["string", "number", "integer", "boolean"] = "string"
    description: str = Field(default="", max_length=1000)
    required: bool = False
    location: Literal["path", "query", "header", "body"] = "query"


class HttpToolRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=2000, description="What the model reads.")
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str = Field(min_length=1, max_length=2000, description="{param} placeholders allowed in the path and query.")
    parameters: list[HttpToolParameterRequest] = Field(default_factory=list, max_length=50)
    headers: dict[str, str] = Field(default_factory=dict, description="Fixed headers; stored encrypted, shown masked.")
    auth: AuthRequest | None = Field(default=None, description="Omit to keep the stored auth (or none).")

    def save(self) -> SaveHttpTool:
        form = HttpToolForm(
            name=self.name,
            description=self.description,
            method=self.method,
            url=self.url,
            parameters=tuple(HttpToolParameter(**p.model_dump()) for p in self.parameters),
            headers=dict(self.headers),
        )
        return SaveHttpTool(form=form, auth=self.auth.to_auth() if self.auth else None)


def _operation(operation: Operation, tool_name: str | None = None) -> OperationResponse:
    return OperationResponse(
        operation_id=operation.operation_id,
        tool_name=tool_name,
        method=operation.method,
        path=operation.path,
        description=operation.description,
        parameters=dict(operation.parameters),
        hints=HintsResponse(read_only=operation.hints.read_only, destructive=operation.hints.destructive),
    )


def _preview(preview: ImportPreview) -> ImportPreviewResponse:
    api = preview.api
    return ImportPreviewResponse(
        title=api.title,
        description=api.description,
        server_url=api.server_url,
        operations=[_operation(o, preview.tool_names.get(o.operation_id)) for o in api.operations],
        warnings=list(api.warnings),
    )


def _diff(diff: OperationDiff) -> OperationDiffResponse:
    return OperationDiffResponse(
        added=[_operation(o) for o in diff.added],
        changed=[_operation(o) for o in diff.changed],
        removed=list(diff.removed),
        unchanged=[_operation(o) for o in diff.unchanged],
    )


def _import(record: ToolImportRecord, names: dict[str, str]) -> dict[str, Any]:
    return {
        "id": record.id,
        "source": record.source.value,
        "name": record.name,
        "identifier": record.identifier,
        "server_url": record.server_url,
        "operations": [_operation(o, names.get(o.operation_id)) for o in record.operations],
        "http_form": dict(record.http_form) if record.http_form is not None else None,
    }


def _detail(record: ToolImportRecord, secrets: StoredSecrets, names: dict[str, str]) -> ToolImportDetailResponse:
    auth = secrets.auth
    return ToolImportDetailResponse(
        **_import(record, names),
        auth=AuthResponse(
            type=auth.type, location=auth.location, name=auth.name, value=auth.value, username=auth.username
        ),
        headers=dict(secrets.headers),
    )


@router.post("/tool-imports/preview", response_model=ImportPreviewResponse)
def preview_tool_import(body: ImportPreviewRequest, caller: AdminDep, services: ServicesDep) -> ImportPreviewResponse:
    """Parse a document and list the tools it would offer. Saves nothing."""
    return _preview(services.custom_tools.preview(caller, body.name, body.source()))


@router.post("/tool-imports", response_model=ToolImportDetailResponse, status_code=status.HTTP_201_CREATED)
def create_tool_import(body: SaveImportRequest, caller: AdminDep, services: ServicesDep) -> ToolImportDetailResponse:
    save = SaveImport(
        name=body.name,
        source=body.source(),
        server_url=body.server_url,
        operation_ids=tuple(body.operations),
        auth=body.auth.to_auth() if body.auth else None,
    )
    record = services.custom_tools.create_import(caller, save)
    _, secrets = services.custom_tools.get_import(caller, record.id)
    return _detail(record, secrets, tool_names(record))


@router.get("/tool-imports", response_model=list[ToolImportResponse])
def list_tool_imports(caller: AdminDep, services: ServicesDep) -> list[ToolImportResponse]:
    records = services.custom_tools.list_imports(caller)
    return [ToolImportResponse(**_import(r, tool_names(r))) for r in records]


@router.get("/tool-imports/{import_id}", response_model=ToolImportDetailResponse)
def get_tool_import(import_id: UUID, caller: AdminDep, services: ServicesDep) -> ToolImportDetailResponse:
    record, secrets = services.custom_tools.get_import(caller, ToolImportId(import_id))
    return _detail(record, secrets, tool_names(record))


@router.put("/tool-imports/{import_id}/preview", response_model=OperationDiffResponse)
def preview_tool_import_update(
    import_id: UUID, body: DocumentRequest, caller: AdminDep, services: ServicesDep
) -> OperationDiffResponse:
    """What saving a new document would add, change, and remove. Saves nothing."""
    return _diff(services.custom_tools.preview_update(caller, ToolImportId(import_id), body.source()))


@router.put("/tool-imports/{import_id}", response_model=ToolImportDetailResponse)
def update_tool_import(
    import_id: UUID, body: SaveImportRequest, caller: AdminDep, services: ServicesDep
) -> ToolImportDetailResponse:
    save = SaveImport(
        name=body.name,
        source=body.source(),
        server_url=body.server_url,
        operation_ids=tuple(body.operations),
        auth=body.auth.to_auth() if body.auth else None,
    )
    record = services.custom_tools.update_import(caller, ToolImportId(import_id), save)
    _, secrets = services.custom_tools.get_import(caller, record.id)
    return _detail(record, secrets, tool_names(record))


@router.delete("/tool-imports/{import_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tool_import(import_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Deletes an import or an HTTP tool."""
    services.custom_tools.delete_import(caller, ToolImportId(import_id))


@router.post("/http-tools", response_model=ToolImportDetailResponse, status_code=status.HTTP_201_CREATED)
def create_http_tool(body: HttpToolRequest, caller: AdminDep, services: ServicesDep) -> ToolImportDetailResponse:
    record = services.custom_tools.create_http_tool(caller, body.save())
    _, secrets = services.custom_tools.get_import(caller, record.id)
    return _detail(record, secrets, tool_names(record))


@router.put("/http-tools/{import_id}", response_model=ToolImportDetailResponse)
def update_http_tool(
    import_id: UUID, body: HttpToolRequest, caller: AdminDep, services: ServicesDep
) -> ToolImportDetailResponse:
    record = services.custom_tools.update_http_tool(caller, ToolImportId(import_id), body.save())
    _, secrets = services.custom_tools.get_import(caller, record.id)
    return _detail(record, secrets, tool_names(record))
