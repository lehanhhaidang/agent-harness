"""What a workspace uses and may use: for its admins, and for the system admin who sets the limits (spec P6-10)."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from controllers.console.admission import AdminDep, SystemAdminDep
from extensions.dependencies import ServicesDep
from libs.caller import WorkspaceId
from services.quotas.contracts import BYTES_PER_MB, QuotaDefaults, WorkspaceQuotas
from services.quotas.service import QuotaReport

router = APIRouter(prefix="/console/api", tags=["quotas"])


class QuotaUse(BaseModel):
    used: int
    limit: int | None = Field(description="Empty: no limit.")


class WorkspaceUsageResponse(BaseModel):
    agents: QuotaUse
    knowledge_bases: QuotaUse
    documents: QuotaUse
    storage_bytes: QuotaUse
    monthly_tokens: QuotaUse = Field(description="Of lent models only, in this calendar month (UTC).")


class WorkspaceQuotasResponse(BaseModel):
    usage: WorkspaceUsageResponse
    own: WorkspaceQuotas = Field(description="Empty values follow the defaults; 0 means no limit.")
    defaults: QuotaDefaults


def _usage(report: QuotaReport) -> WorkspaceUsageResponse:
    usage, limits = report.usage, report.limits

    def use(used: int, limit: int) -> QuotaUse:
        return QuotaUse(used=used, limit=limit or None)

    return WorkspaceUsageResponse(
        agents=use(usage.agents, limits.agents),
        knowledge_bases=use(usage.knowledge_bases, limits.knowledge_bases),
        documents=use(usage.documents, limits.documents),
        storage_bytes=use(usage.storage_bytes, limits.storage_mb * BYTES_PER_MB),
        monthly_tokens=use(usage.month_tokens, limits.monthly_tokens),
    )


def _quotas(report: QuotaReport) -> WorkspaceQuotasResponse:
    return WorkspaceQuotasResponse(usage=_usage(report), own=report.own, defaults=report.defaults)


@router.get("/workspace/usage", response_model=WorkspaceUsageResponse)
def get_workspace_usage(caller: AdminDep, services: ServicesDep) -> WorkspaceUsageResponse:
    return _usage(services.quotas.mine(caller))


@router.get("/system/workspaces/{workspace_id}/quotas", response_model=WorkspaceQuotasResponse)
def get_workspace_quotas(workspace_id: UUID, _: SystemAdminDep, services: ServicesDep) -> WorkspaceQuotasResponse:
    return _quotas(services.quotas.workspace(WorkspaceId(workspace_id)))


@router.put("/system/workspaces/{workspace_id}/quotas", response_model=WorkspaceQuotasResponse)
def save_workspace_quotas(
    workspace_id: UUID, body: WorkspaceQuotas, caller: SystemAdminDep, services: ServicesDep
) -> WorkspaceQuotasResponse:
    """A lower limit removes nothing; it only stops additions."""
    return _quotas(services.quotas.save(caller, WorkspaceId(workspace_id), body))
