"""Records and port of the readiness slice: what still blocks a working chat on an app (spec P2-08)."""

from dataclasses import dataclass
from typing import Literal, Protocol

from enums.deployments import DeploymentKind
from libs.caller import AppId, WorkspaceId

CheckStatus = Literal["done", "missing", "blocked", "warning"]
"""Statuses of Stripe's TaskList pattern; `missing` and `blocked` make an app not ready."""
SubjectKind = Literal["app", "role", "knowledge_base", "deployment", "tool"]


@dataclass(frozen=True, slots=True)
class RoleState:
    id: str
    name: str
    model_provider: str | None
    model_name: str | None
    published: bool


@dataclass(frozen=True, slots=True)
class KnowledgeState:
    id: str
    name: str
    reader_role_ids: frozenset[str]
    indexed: bool
    """An external base counts as indexed; an internal one needs at least one ready document."""


@dataclass(frozen=True, slots=True)
class DeploymentState:
    id: str
    name: str
    kind: DeploymentKind
    enabled: bool
    role_ids: frozenset[str]
    """Roles the deployment may give: anonymous role, mapped roles, fixed roles of its API keys."""
    anonymous_ready: bool
    """Anonymous access on, with a role and (for widgets) at least one allowed origin."""
    host_sign_in: bool
    """A signing key or JWKS URL is configured."""
    replaced: bool = False
    """Console only: another app's console deployment is the active one."""


@dataclass(frozen=True, slots=True)
class ToolState:
    """An attached tool that is enabled."""

    name: str
    usable: bool
    """False: no credentials, waiting for approval, or gone."""
    blocked_for_all: bool
    changed: bool
    nested_approval: bool
    """An app called as a tool has tools that need approval, which are refused inside it."""


class ToolStates(Protocol):
    def of_app(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[ToolState, ...]: ...

    @property
    def warn_above(self) -> int:
        """More enabled tools than this make models choose worse."""
        ...


@dataclass(frozen=True, slots=True)
class AppState:
    app_id: AppId
    model_provider: str | None
    model_name: str | None
    configured_providers: frozenset[str]
    roles: tuple[RoleState, ...]
    knowledge: tuple[KnowledgeState, ...]
    deployments: tuple[DeploymentState, ...]


@dataclass(frozen=True, slots=True)
class CheckSubject:
    kind: SubjectKind
    id: str
    name: str


@dataclass(frozen=True, slots=True)
class ReadinessCheck:
    code: str
    status: CheckStatus
    subject: CheckSubject
    fix: str
    """Admin UI route where the admin fixes it."""


@dataclass(frozen=True, slots=True)
class Readiness:
    ready: bool
    checks: tuple[ReadinessCheck, ...]


class ReadinessSource(Protocol):
    def app_state(self, workspace_id: WorkspaceId, app_id: AppId) -> AppState:
        """Raises `AppNotFoundError`."""
        ...
