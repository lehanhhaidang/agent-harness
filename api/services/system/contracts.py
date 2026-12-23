"""Contracts of the system admin's area: installation settings and workspaces (spec P6-10)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from libs.caller import AccountId, WorkspaceId
from services.managed_models.contracts import ManagedModelUse
from services.quotas.contracts import QuotaDefaults

MAX_FILE_MB = 100
"""Above this the web server cuts the request (`proxyClientMaxBodySize` in `web/next.config.ts`)."""
MAX_BLOCKING_SECONDS = 140
"""Above this the web server gives up first (`proxyTimeout` in `web/next.config.ts`)."""

Ceiling = Annotated[int, Field(ge=0, le=100_000)]


class SignUpSettings(BaseModel):
    """Suggested defaults; the system admin decides."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    enabled: bool = Field(default=False, description="Let anyone create an account with its own workspace.")
    max_per_ip_per_hour: int = Field(
        default=5, ge=0, le=10_000, description="Sign-ups one IP address may make per hour (0: no limit)."
    )


class RateCeilings(BaseModel):
    """The most a workspace may set per deployment. 0: no ceiling."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    messages_per_end_user_per_minute: Ceiling = 0
    messages_per_deployment_per_minute: Ceiling = 0
    max_active_runs: Ceiling = Field(default=0, description="Answers a deployment may generate at once.")
    session_starts_per_ip_per_minute: Ceiling = 0
    messages_per_api_key_per_minute: Ceiling = 0


class SystemLimits(BaseModel):
    """Suggested defaults; the system admin decides. They hold for every workspace."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    max_file_mb: int = Field(
        default=100,
        ge=1,
        le=MAX_FILE_MB,
        description="The largest file a workspace may allow. The Admin UI passes on no request much larger than this.",
    )
    blocking_timeout_seconds: int = Field(
        default=120,
        ge=1,
        le=MAX_BLOCKING_SECONDS,
        description="How long a blocking /v1 request waits for the answer. The Admin UI cuts requests soon after.",
    )
    workflow_run_days: int = Field(default=30, ge=1, le=3650, description="Workflow runs are deleted this long after.")
    deployments_per_agent: int = Field(default=20, ge=1, le=1000)
    api_keys_per_deployment: int = Field(default=10, ge=1, le=1000)
    channels_per_workspace: int = Field(default=20, ge=1, le=1000, description="Bots of messaging channels.")
    mcp_servers_per_workspace: int = Field(default=20, ge=0, le=1000)
    http_credentials_per_workspace: int = Field(default=50, ge=1, le=1000)
    questions_per_set: int = Field(default=500, ge=1, le=10_000, description="Questions of one evaluation set.")
    evaluations_at_once: int = Field(default=3, ge=1, le=100, description="Running evaluations of one workspace.")
    rates: RateCeilings = RateCeilings()
    quotas: QuotaDefaults = QuotaDefaults()


@dataclass(frozen=True, slots=True)
class WorkspaceSummary:
    """What the system admin sees of a workspace: never its documents, conversations, or keys."""

    id: WorkspaceId
    name: str
    owner_name: str
    owner_email: str
    created_at: datetime
    last_sign_in_at: datetime | None
    """When the owner last signed in."""
    locked_at: datetime | None
    members: int
    agents: int
    knowledge_bases: int
    documents: int
    stored_bytes: int


@dataclass(frozen=True, slots=True)
class WorkspacePage:
    items: tuple[WorkspaceSummary, ...]
    total: int


# ---------- errors ----------


class SystemAdminError(Exception):
    """Base of the errors of this area."""

    message = "The system setting could not be changed."


class SystemAreaHiddenError(SystemAdminError):
    message = "Not found."


class WorkspaceNotFoundError(SystemAdminError):
    message = "The workspace does not exist."


class SystemCredentialNotFoundError(SystemAdminError):
    message = "This key does not exist."


class SystemCredentialInUseError(SystemAdminError):
    message = "A workspace still uses this key. Remove its models first."


class ManagedModelNotFoundError(SystemAdminError):
    message = "This model does not exist in the workspace."


class NameTakenError(SystemAdminError):
    message = "This name is already used."


class ManagedNameReservedError(SystemAdminError):
    message = "A knowledge base still uses an embedding model with this name."


class UnsupportedModelKindError(SystemAdminError):
    message = "This provider has no models of this kind."


class ManagedModelInUseError(SystemAdminError):
    def __init__(self, used_by: tuple[ManagedModelUse, ...]) -> None:
        self.used_by = used_by
        self.message = f"This model is used by: {', '.join(use.name for use in used_by)}."
        super().__init__(self.message)


class OwnWorkspaceError(SystemAdminError):
    """Locking it would lock the system admin out."""

    message = "You cannot lock the workspace you are signed in to."


# ---------- ports ----------


class SystemSettingStore(Protocol):
    def read(self, section: str) -> Mapping[str, Any] | None: ...

    def write(self, section: str, value: Mapping[str, Any], by: AccountId) -> None: ...


class WorkspaceDirectory(Protocol):
    def list(self, search: str, limit: int, offset: int) -> WorkspacePage:
        """Newest first. `search` matches the workspace's name and its owner's name or email."""
        ...

    def set_locked(self, workspace_id: WorkspaceId, at: datetime | None) -> bool:
        """False when the workspace does not exist. A workspace that is already locked keeps its time."""
        ...
