"""Workflows of the workspace: drafts, publishing, versions, and turning them on (spec P4-05, items 1, 2, 10)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep
from extensions.dependencies import ServicesDep
from services.workflows.contracts import (
    MAX_DESCRIPTION,
    MAX_NAME,
    DraftSaved,
    VersionRecord,
    VersionSummary,
    WorkflowId,
    WorkflowRecord,
    WorkflowSummary,
)

router = APIRouter(prefix="/console/api/workflows", tags=["workflows"])


class WorkflowInfoBody(BaseModel):
    name: str = Field(min_length=1, max_length=MAX_NAME)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)


class DraftBody(BaseModel):
    graph: dict[str, Any] = Field(description='The graph as the canvas holds it: `{"nodes": [...], "edges": [...]}`.')


class EnabledBody(BaseModel):
    enabled: bool


class ProblemResponse(BaseModel):
    code: str
    node: str | None = Field(description="The node's key; null for a problem of the whole graph.")
    setting: str | None = Field(description="The setting or output handle at fault, when there is one.")


class WorkflowSummaryResponse(BaseModel):
    id: UUID
    name: str
    description: str
    enabled: bool
    published_version: int | None = Field(description="The version triggers run; null until the first publish.")
    updated_at: datetime


class WorkflowResponse(WorkflowSummaryResponse):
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
    return WorkflowSummaryResponse(
        id=summary.id,
        name=summary.name,
        description=summary.description,
        enabled=summary.enabled,
        published_version=summary.published_version,
        updated_at=summary.updated_at,
    )


def _workflow(record: WorkflowRecord) -> WorkflowResponse:
    return WorkflowResponse(
        **_summary(record.summary).model_dump(), draft=dict(record.draft), draft_updated_at=record.draft_updated_at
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


@router.get("", response_model=list[WorkflowSummaryResponse])
def list_workflows(caller: AdminDep, services: ServicesDep) -> list[WorkflowSummaryResponse]:
    """The workspace's workflows, by name."""
    return [_summary(item) for item in services.workflows.all(caller)]


@router.post("", response_model=WorkflowResponse, status_code=status.HTTP_201_CREATED)
def create_workflow(body: WorkflowInfoBody, caller: AdminDep, services: ServicesDep) -> WorkflowResponse:
    """A new workflow, off, whose draft is a Start node joined to an End node."""
    return _workflow(services.workflows.create(caller, body.name, body.description))


@router.get("/{workflow_id}", response_model=WorkflowResponse)
def get_workflow(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> WorkflowResponse:
    return _workflow(services.workflows.get(caller, WorkflowId(workflow_id)))


@router.put("/{workflow_id}", response_model=WorkflowResponse)
def rename_workflow(
    workflow_id: UUID, body: WorkflowInfoBody, caller: AdminDep, services: ServicesDep
) -> WorkflowResponse:
    return _workflow(services.workflows.rename(caller, WorkflowId(workflow_id), body.name, body.description))


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> None:
    """Delete the workflow with its versions."""
    services.workflows.delete(caller, WorkflowId(workflow_id))


@router.put("/{workflow_id}/draft", response_model=DraftSavedResponse)
def save_draft(workflow_id: UUID, body: DraftBody, caller: AdminDep, services: ServicesDep) -> DraftSavedResponse:
    """Save the draft as the admin edits; the last save wins. `422 invalid_graph` when it is not a graph."""
    return _saved(services.workflows.save_draft(caller, WorkflowId(workflow_id), body.graph))


@router.post("/{workflow_id}/publish", response_model=VersionSummaryResponse, status_code=status.HTTP_201_CREATED)
def publish_workflow(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> VersionSummaryResponse:
    """Publish the draft as the next version. `422 invalid_workflow` lists every problem in `problems`."""
    return _version_summary(services.workflows.publish(caller, WorkflowId(workflow_id)))


@router.get("/{workflow_id}/versions", response_model=list[VersionSummaryResponse])
def list_versions(workflow_id: UUID, caller: AdminDep, services: ServicesDep) -> list[VersionSummaryResponse]:
    """Published versions, newest first."""
    return [_version_summary(item) for item in services.workflows.versions(caller, WorkflowId(workflow_id))]


@router.get("/{workflow_id}/versions/{version}", response_model=VersionResponse)
def get_version(workflow_id: UUID, version: int, caller: AdminDep, services: ServicesDep) -> VersionResponse:
    return _version(services.workflows.version(caller, WorkflowId(workflow_id), version))


@router.post("/{workflow_id}/versions/{version}/restore", response_model=WorkflowResponse)
def restore_version(workflow_id: UUID, version: int, caller: AdminDep, services: ServicesDep) -> WorkflowResponse:
    """Copy a published version back to the draft."""
    return _workflow(services.workflows.restore(caller, WorkflowId(workflow_id), version))


@router.put("/{workflow_id}/enabled", response_model=WorkflowResponse)
def set_enabled(workflow_id: UUID, body: EnabledBody, caller: AdminDep, services: ServicesDep) -> WorkflowResponse:
    """Turn the workflow on or off. `422 workflow_not_published` when it has no published version."""
    return _workflow(services.workflows.set_enabled(caller, WorkflowId(workflow_id), body.enabled))
