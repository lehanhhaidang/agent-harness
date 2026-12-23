"""Records, ports, and errors of the Setup Agent slice (spec P4-03).

Invariants:
- Each workspace has at most one Setup Agent: a managed app (`apps.managed = "setup_agent"`) with a
  `console` deployment, its tools, and a managed guide knowledge base. Nothing but this slice writes them, and no
  admin list or endpoint reaches them.
- Bringing a workspace to the shipped version overwrites everything of the Setup Agent except the admin's two
  choices: whether it is on, and its model.
- The Setup Agent is the only app with an enabled `console` deployment.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from domain.appearance import DeploymentAppearance
from libs.caller import AppId, WorkspaceId
from services.apps.contracts import ModelChoice
from services.knowledge.contracts import DocumentId, KnowledgeBaseId

MANAGED_APP = "setup_agent"
MANAGED_GUIDE = "setup_agent_guide"
APP_NAME = "Setup Agent (built-in)"
GUIDE_NAME = "Agent Harness guide (built-in)"
APPEARANCE = DeploymentAppearance(title="Setup Agent", launcher_label="Setup Agent")
"""How its chat shows in the Admin UI: named, so it is not mistaken for one of the admin's chatbots. The welcome and
starter text stay the widget's own, in the Admin UI's language."""


@dataclass(frozen=True, slots=True)
class GuidePage:
    name: str
    """The file name, such as `02-model-providers.md`."""
    content: bytes

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


@dataclass(frozen=True, slots=True)
class ShippedTool:
    name: str
    fingerprint: str
    """Of the tool's current definition, so the attachment is not reported as changed."""
    source_id: str
    """The native plugin's name."""


@dataclass(frozen=True, slots=True)
class SetupAgentBundle:
    """What one release ships: the prompt, the tools, and the guide."""

    prompt: str
    tools: tuple[ShippedTool, ...]
    guide: tuple[GuidePage, ...]
    appearance: DeploymentAppearance = APPEARANCE

    @property
    def version(self) -> str:
        parts = [self.prompt, repr(self.appearance), *(f"{t.name}:{t.fingerprint}" for t in self.tools)]
        parts += [f"{page.name}:{page.content_hash}" for page in self.guide]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class SetupAgentState:
    app_id: AppId
    guide_id: KnowledgeBaseId | None
    """None until the first install finished creating the guide."""
    version: str | None
    """The version whose install finished; None while one is unfinished."""
    enabled: bool
    """Its `console` deployment is on."""
    model: ModelChoice
    """What the admin chose, or the default filled in at install; empty when neither existed."""


@dataclass(frozen=True, slots=True)
class GuideDocument:
    id: DocumentId
    name: str
    content_hash: str


@dataclass(frozen=True, slots=True)
class SetupAgentSettings:
    enabled: bool
    model: ModelChoice
    """The model it uses; empty when no provider has a key."""
    ready: bool
    """The model's provider has a saved key, so the agent can answer; otherwise the Admin UI shows the welcome."""


class SetupAgentStore(Protocol):
    """The managed rows only; the prompt, the console deployment, the tools, and the guide's documents go through
    the stores of their own slices."""

    def workspaces(self) -> list[WorkspaceId]: ...

    def state(self, workspace_id: WorkspaceId) -> SetupAgentState | None: ...

    def ensure_app(self, workspace_id: WorkspaceId, default_model: ModelChoice) -> AppId:
        """The managed app, created when missing (no widget, unlike apps the admin creates).

        Locks the workspace, so two processes installing at once create one app.
        """
        ...

    def ensure_guide(self, workspace_id: WorkspaceId) -> KnowledgeBaseId:
        """The managed guide knowledge base, created when missing (keyword search, no embedding model)."""
        ...

    def guide_documents(self, workspace_id: WorkspaceId, guide_id: KnowledgeBaseId) -> tuple[GuideDocument, ...]: ...

    def set_model(self, workspace_id: WorkspaceId, model: ModelChoice) -> None: ...

    def set_appearance(self, workspace_id: WorkspaceId, appearance: DeploymentAppearance) -> None:
        """Of its `console` deployment."""
        ...

    def finish_install(self, workspace_id: WorkspaceId, version: str) -> None: ...

    def hides(self, kind: str, resource_id: UUID) -> bool:
        """Whether the id belongs to a managed app or knowledge base. `kind` is `app`, `deployment`, or `kb`."""
        ...


class ModelOptions(Protocol):
    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]: ...

    def installed(self) -> Sequence[str]:
        """Installed model providers, in the order a default is taken from."""
        ...

    def suggested_model(self, workspace_id: WorkspaceId, provider: str) -> str | None: ...

    def require_model(self, workspace_id: WorkspaceId, provider: str | None, model: str | None) -> None:
        """Raises `ModelNotAvailableError` for a model of the managed provider that is not lent."""
        ...


class SetupAgentError(Exception):
    """Base error of the Setup Agent slice. `message` is safe to show to the admin."""

    message = "The Setup Agent could not be changed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message


class ProviderNotConfiguredError(SetupAgentError):
    message = "Save this provider's key before choosing one of its models."
