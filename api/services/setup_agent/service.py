"""Setup Agent use cases: install it in every workspace, keep it at the shipped version, and its two settings.

Installing goes through the stores of each slice (prompts, the console deployment, tool attachments, knowledge),
step by step; each step converges, so an interrupted install finishes on the next run. The version is recorded
last. A guide page whose bytes did not change keeps its document and its index.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from domain.tools.policy import RoleMode
from enums.tool_policy import ToolApprover, ToolMode
from enums.tools import ToolSource
from libs.caller import AdminCaller, AppId, RoleId, WorkspaceId
from services.apps.contracts import ModelChoice, PromptStore
from services.chat.contracts import ChatConfig, ChatConfigSource, ChatNotConfiguredError, Owner
from services.deployments.contracts import ConsoleDeploymentInput, DeploymentStore
from services.files.contracts import FileKey, FileStore, StoredFile
from services.knowledge.contracts import (
    AppKnowledge,
    AppKnowledgeStore,
    IndexQueue,
    KnowledgeBaseId,
    KnowledgeStore,
    NewDocument,
)
from services.setup_agent.contracts import (
    GuidePage,
    ModelOptions,
    ProviderNotConfiguredError,
    SetupAgentBundle,
    SetupAgentSettings,
    SetupAgentState,
    SetupAgentStore,
)
from services.tool_policy.contracts import AttachedTool, AttachmentId, ToolPolicyStore

logger = logging.getLogger(__name__)
GUIDE_EXTENSION = "md"
MAX_TOOLS = 50
"""Above the Setup Agent's own tools; the per-app limit of admins does not apply to it."""


@dataclass(frozen=True, slots=True)
class SetupAgentService:
    """Invariants: see the slice's contracts. Safe to run again and from several processes at once: an unchanged
    version does nothing, and the managed rows are created under a workspace lock."""

    store: SetupAgentStore
    prompts: PromptStore
    deployments: DeploymentStore
    tools: ToolPolicyStore
    knowledge: KnowledgeStore
    app_knowledge: AppKnowledgeStore
    files: FileStore
    index_queue: IndexQueue
    models: ModelOptions
    bundle: Callable[[WorkspaceId], SetupAgentBundle]
    """The shipped prompt, tools (with their fingerprints in that workspace), and guide pages."""
    new_id: Callable[[], UUID]
    new_code: Callable[[], str]
    """A code for the console deployment."""

    # ---------- installing ----------

    def ensure_all(self) -> None:
        """At startup: bring every workspace's Setup Agent to the shipped version."""
        for workspace_id in self.store.workspaces():
            self.ensure(workspace_id)

    def ensure(self, workspace_id: WorkspaceId) -> None:
        """Install the Setup Agent, or bring it to the shipped version; nothing when it is there already."""
        bundle = self.bundle(workspace_id)
        current = self.store.state(workspace_id)
        if current is not None and current.version == bundle.version:
            return
        app_id, role_id = self.store.ensure_app(workspace_id, self._default_model(workspace_id))
        self._publish(workspace_id, role_id, bundle.prompt)
        enabled = True if current is None else current.enabled
        self.deployments.upsert_console_deployment(
            workspace_id,
            app_id,
            default_code=self.new_code(),
            data=ConsoleDeploymentInput(enabled=enabled, owner_role_id=role_id, admin_role_id=role_id),
        )
        self.store.set_appearance(workspace_id, bundle.appearance)
        self._attach(workspace_id, app_id, role_id, bundle)
        guide_id = self.store.ensure_guide(workspace_id)
        self.knowledge.grant_knowledge_base_roles(workspace_id, guide_id, [role_id])
        self.app_knowledge.set_app_knowledge(workspace_id, app_id, AppKnowledge(knowledge_base_ids=(guide_id,)))
        self._replace_guide(workspace_id, guide_id, bundle.guide)
        self.store.finish_install(workspace_id, bundle.version)
        logger.info("Setup Agent of workspace %s is at version %s", workspace_id, bundle.version[:12])

    def _publish(self, workspace_id: WorkspaceId, role_id: RoleId, prompt: str) -> None:
        history = self.prompts.history(workspace_id, role_id)
        if history and history[0].content == prompt:
            return
        self.prompts.save_draft(workspace_id, role_id, prompt)
        self.prompts.publish(workspace_id, role_id, prompt, None)

    def _attach(self, workspace_id: WorkspaceId, app_id: AppId, role_id: RoleId, bundle: SetupAgentBundle) -> None:
        """Exactly the shipped tools, `allow` for the role, with the suggested settings."""
        shipped = {tool.name: tool for tool in bundle.tools}
        attached = {a.tool: a for a in self.tools.list(workspace_id, app_id)}
        for name in attached.keys() - shipped.keys():
            self.tools.delete(workspace_id, app_id, name)
        for name, tool in shipped.items():
            fresh = AttachedTool(
                id=attached[name].id if name in attached else AttachmentId(self.new_id()),
                workspace_id=workspace_id,
                app_id=app_id,
                tool=name,
                source=ToolSource.NATIVE,
                source_id=tool.source_id,
                fingerprint=tool.fingerprint,
                modes={role_id: RoleMode(ToolMode.ALLOW)},
                approver=ToolApprover.END_USER,
            )
            if name in attached:
                self.tools.save(fresh)
            else:
                self.tools.create(fresh, MAX_TOOLS)

    def _replace_guide(
        self, workspace_id: WorkspaceId, guide_id: KnowledgeBaseId, pages: tuple[GuidePage, ...]
    ) -> None:
        shipped = {page.name: page for page in pages}
        current = self.store.guide_documents(workspace_id, guide_id)
        kept = {d.name for d in current if d.name in shipped and d.content_hash == shipped[d.name].content_hash}
        for document in current:
            if document.name not in kept:
                for key in self.knowledge.delete_document(workspace_id, guide_id, document.id).keys:
                    self.files.delete(key)
        for page in pages:
            if page.name in kept:
                continue
            key = FileKey(f"files/{workspace_id}/{self.new_id()}.{GUIDE_EXTENSION}")
            self.files.save(key, page.content)
            stored = StoredFile(key, workspace_id, page.name, GUIDE_EXTENSION, len(page.content), page.content_hash)
            record = self.knowledge.add_document(workspace_id, guide_id, NewDocument(stored, page.name, None))
            self.index_queue.enqueue(workspace_id, guide_id, record.id)

    # ---------- settings ----------

    def settings(self, caller: AdminCaller) -> SetupAgentSettings:
        state = self._state(caller.workspace_id)
        model = state.model if state.model.provider else self._default_model(caller.workspace_id)
        return SetupAgentSettings(state.enabled, model, self._ready(caller.workspace_id, model))

    def update(self, caller: AdminCaller, enabled: bool, model: ModelChoice | None) -> SetupAgentSettings:
        """`model` None uses the default: the first provider with a saved key, with its suggested model.

        Raises `ProviderNotConfiguredError` for a model whose provider has no saved key.
        """
        workspace_id = caller.workspace_id
        if model is not None and model.provider and not self._ready(workspace_id, model):
            raise ProviderNotConfiguredError
        chosen = model if model is not None and model.provider else self._default_model(workspace_id)
        state = self._state(workspace_id)
        self.store.set_model(workspace_id, chosen)
        self.deployments.upsert_console_deployment(
            workspace_id,
            state.app_id,
            default_code=self.new_code(),
            data=ConsoleDeploymentInput(enabled=enabled, owner_role_id=state.role_id, admin_role_id=state.role_id),
        )
        return SetupAgentSettings(enabled, chosen, self._ready(workspace_id, chosen))

    def fill_model(self, workspace_id: WorkspaceId, app_id: AppId) -> bool:
        """Give the Setup Agent the default model when it has none: a key may have been saved since it was
        installed. True when `app_id` is the Setup Agent and it got one."""
        state = self.store.state(workspace_id)
        if state is None or state.app_id != app_id or state.model.provider:
            return False
        default = self._default_model(workspace_id)
        if not default.provider:
            return False
        self.store.set_model(workspace_id, default)
        return True

    def hides(self, kind: str, resource_id: UUID) -> bool:
        """Whether an admin request names something of the Setup Agent, which must look missing (spec P4-03, 7)."""
        return self.store.hides(kind, resource_id)

    # ---------- helpers ----------

    def _state(self, workspace_id: WorkspaceId) -> SetupAgentState:
        state = self.store.state(workspace_id)
        if state is None:
            self.ensure(workspace_id)
            state = self.store.state(workspace_id)
        if state is None:
            raise RuntimeError("the Setup Agent could not be installed")
        return state

    def _default_model(self, workspace_id: WorkspaceId) -> ModelChoice:
        configured = self.models.configured_providers(workspace_id)
        for provider in self.models.installed():
            if provider in configured:
                return ModelChoice(provider=provider, model=self.models.suggested_model(provider))
        return ModelChoice()

    def _ready(self, workspace_id: WorkspaceId, model: ModelChoice) -> bool:
        if not (model.provider and model.model):
            return False
        return model.provider in self.models.configured_providers(workspace_id)


@dataclass(frozen=True, slots=True)
class SetupAgentChatConfigs:
    """`ChatConfigSource` that gives the Setup Agent its default model on first use, then resolves as usual."""

    inner: ChatConfigSource
    agent: SetupAgentService

    def resolve(self, owner: Owner, role: str) -> ChatConfig:
        try:
            return self.inner.resolve(owner, role)
        except ChatNotConfiguredError:
            if not self.agent.fill_model(owner.workspace_id, owner.app_id):
                raise
            return self.inner.resolve(owner, role)
