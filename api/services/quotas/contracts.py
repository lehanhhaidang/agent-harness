"""How much one workspace may hold (spec P6-10). The system admin sets the limits; 0 means no limit."""

from dataclasses import dataclass
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, Field

from libs.caller import WorkspaceId

BYTES_PER_MB = 1024 * 1024

Count = Annotated[int, Field(ge=0, le=1_000_000)]
Megabytes = Annotated[int, Field(ge=0, le=100_000_000)]
Tokens = Annotated[int, Field(ge=0, le=10**15)]


class QuotaDefaults(BaseModel):
    """For every workspace without a value of its own. 0: no limit."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    agents: Count = 0
    knowledge_bases: Count = 0
    documents: Count = 0
    storage_mb: Megabytes = Field(default=0, description="Uploaded files and workflow files together.")
    monthly_tokens: Tokens = Field(default=0, description="Input and output tokens of lent models per calendar month.")


class WorkspaceQuotas(BaseModel):
    """One workspace's own values. Empty: the default. 0: no limit."""

    model_config = ConfigDict(frozen=True)

    agents: Count | None = None
    knowledge_bases: Count | None = None
    documents: Count | None = None
    storage_mb: Megabytes | None = None
    monthly_tokens: Tokens | None = None

    def over(self, defaults: QuotaDefaults) -> QuotaDefaults:
        """The limits in force."""
        return defaults.model_copy(update=self.model_dump(exclude_none=True))


@dataclass(frozen=True, slots=True)
class WorkspaceUsage:
    """What the Setup Agent and workflows install for themselves is not counted."""

    agents: int
    knowledge_bases: int
    documents: int
    storage_bytes: int
    month_tokens: int


# ---------- errors ----------


class QuotaReachedError(Exception):
    """The workspace is full. `message` is safe to show to the admin."""

    message = "This workspace has reached its limit."

    def __init__(self) -> None:
        super().__init__(self.message)


class AgentQuotaReachedError(QuotaReachedError):
    message = "This workspace has reached its limit of agents."


class KnowledgeBaseQuotaReachedError(QuotaReachedError):
    message = "This workspace has reached its limit of knowledge bases."


class DocumentQuotaReachedError(QuotaReachedError):
    message = "This workspace has reached its limit of documents."


class StorageQuotaReachedError(QuotaReachedError):
    message = "This workspace has no storage left for this file."


# ---------- ports ----------


class QuotaStore(Protocol):
    def workspace_name(self, workspace_id: WorkspaceId) -> str | None: ...

    def defaults(self) -> QuotaDefaults: ...

    def own(self, workspace_id: WorkspaceId) -> WorkspaceQuotas: ...

    def save(self, workspace_id: WorkspaceId, quotas: WorkspaceQuotas) -> None: ...

    def usage(self, workspace_id: WorkspaceId) -> WorkspaceUsage: ...
