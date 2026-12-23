"""Admin tool use cases: each one calls the Admin UI's own use case as the admin who chats (spec P4-02).

Every method takes the run's `ToolContext`, rebuilds the admin from the run (`AdminCallers`), refuses to touch the
run's own app, and returns a small JSON-ready result for the model. Use case errors become `AdminToolRefusedError`
with the message the Admin UI would show. Confirmation is not decided here: the run's toolset asks the person
chatting before a call reaches these methods (items 2-4).
"""

from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any

from enums.deployments import DeploymentKind
from enums.tools import ToolErrorCode
from libs.caller import AdminCaller, AppId, ChatCaller, DeploymentId
from services.admin_tools.contracts import AdminCallers, AdminToolRefusedError
from services.apps.contracts import AppRecord, AppsError, ModelChoice
from services.apps.service import AppService, AppSettingsInput, PromptService
from services.chat.contracts import RunRecord
from services.deployments.contracts import DeploymentPatch, DeploymentRecord, DeploymentsError
from services.deployments.service import DeploymentService
from services.knowledge.app_knowledge import AppKnowledgeService
from services.knowledge.contracts import EmbeddingChoice, KnowledgeBaseId, KnowledgeBaseSettings, KnowledgeError
from services.knowledge.service import KnowledgeService
from services.providers.contracts import ProvidersError
from services.providers.service import ProviderService
from services.quotas.contracts import QuotaReachedError
from services.readiness.service import ReadinessService
from services.tools.contracts import ToolContext

PROMPT_PREVIEW_CHARS = 500
NOT_ALLOWED = (
    "Only an owner or admin chatting in the Admin UI can do this. Nothing was changed; tell the user to sign in "
    "to the Admin UI as an admin."
)
NEW_WIDGET_NAME = "Web widget"
NO_WIDGET = "This agent has no widget yet. set_widget_access creates one."
OWN_APP = "This assistant cannot change its own app. Nothing was changed; the admin can change it on the Admin UI."


@dataclass(frozen=True, slots=True)
class WidgetAccess:
    """A change to a widget; None leaves a value as it is."""

    enabled: bool | None = None
    allowed_origins: Sequence[str] | None = None
    anonymous_access: bool | None = None
    """Lets visitors chat without signing in on the host site."""
    deployment_id: DeploymentId | None = None
    """Which widget; needed only when the agent has several."""


@dataclass(frozen=True, slots=True)
class AdminToolService:
    callers: AdminCallers
    apps: AppService
    prompts: PromptService
    providers: ProviderService
    knowledge: KnowledgeService
    app_knowledge: AppKnowledgeService
    deployments: DeploymentService
    readiness: ReadinessService
    public_url: str | None = None
    """Where the widget's loader is served, for the embed snippet; None when the operator did not set it."""

    # ---------- group A: read ----------

    def workspace_overview(self, context: ToolContext) -> dict[str, Any]:
        """Providers (whether a key is saved, never the key), apps with what they still lack, knowledge bases."""
        caller = self._admin(context)
        with _refusals():
            providers = [
                {"name": p.manifest.name, "label": p.manifest.label, "key_saved": p.configured}
                for p in self.providers.list(caller)
            ]
            apps = [self._app_summary(caller, app, context) for app in self.apps.list_apps(caller)]
            bases = [
                {
                    "id": str(kb.id),
                    "name": kb.settings.name,
                    "documents": kb.document_count,
                    "search": kb.search_mode.value,
                }
                for kb in self.knowledge.list_knowledge_bases(caller)
            ]
        return {"providers": providers, "apps": apps, "knowledge_bases": bases}

    def app_details(self, context: ToolContext, app_id: AppId) -> dict[str, Any]:
        caller = self._admin(context)
        with _refusals():
            app = self.apps.get(caller, app_id)
            prompt = self._prompt(caller, app_id)
            knowledge = self.app_knowledge.get(caller, app_id)
            deployments = [_deployment(d) for d in self.deployments.list_by_app(caller, app_id)]
        return {
            "id": str(app.id),
            "name": app.settings.name,
            "model": _model(app.settings.model),
            "prompt": prompt,
            "knowledge_base_ids": [str(kb) for kb in knowledge.knowledge_base_ids],
            "deployments": deployments,
            "this_assistant": app.id == context.app_id,
        }

    def check_provider(self, context: ToolContext, provider: str, model: str) -> dict[str, Any]:
        caller = self._admin(context)
        with _refusals():
            check = self.providers.check_connection(caller, provider, model)
        return {"ok": check.ok, "problem": None if check.ok else (check.message or str(check.error_kind))}

    def embed_snippet(
        self, context: ToolContext, app_id: AppId, deployment_id: DeploymentId | None = None
    ) -> dict[str, Any]:
        caller = self._admin(context)
        with _refusals():
            widget = self._widget(caller, app_id, deployment_id)
        if widget is None:
            return {"widget": None, "message": NO_WIDGET}
        origin = self.public_url or "https://<your Agent Harness address>"
        settings = f'appCode: "{widget.code}"'
        if widget.anonymous_enabled:
            settings += f', siteKey: "{widget.site_key}"'
        loader = f'<script src="{origin}/embed.js"></script>'
        return {
            "widget": {"id": str(widget.id), "name": widget.name},
            "enabled": widget.enabled,
            "allowed_origins": list(widget.allowed_origins),
            "snippet": f"{loader}\n<script>HarnessChat.init({{ {settings} }});</script>",
        }

    # ---------- group B: create or change, confirmed by default ----------

    def create_app(self, context: ToolContext, name: str, model: ModelChoice) -> dict[str, Any]:
        caller = self._admin(context)
        with _refusals():
            app = self.apps.create(caller, AppSettingsInput(name=name, model=model))
        return {"id": str(app.id), "name": app.settings.name, "model": _model(app.settings.model)}

    def update_app(
        self, context: ToolContext, app_id: AppId, name: str | None, model: ModelChoice | None
    ) -> dict[str, Any]:
        caller = self._admin(context)
        _not_own(context, app_id)
        with _refusals():
            current = self.apps.get(caller, app_id).settings
            data = AppSettingsInput(
                name=name if name is not None else current.name,
                model=model if model is not None else current.model,
                show_tool_activity=current.show_tool_activity,
                memory_tokens=current.memory_tokens,
                summarize_history=current.summarize_history,
            )
            app = self.apps.update(caller, app_id, data)
        return {"id": str(app.id), "name": app.settings.name, "model": _model(app.settings.model)}

    def save_prompt_draft(self, context: ToolContext, app_id: AppId, content: str) -> dict[str, Any]:
        caller = self._admin(context)
        _not_own(context, app_id)
        with _refusals():
            state = self.prompts.save_draft(caller, app_id, content)
        return {"app_id": str(app_id), "draft_saved": True, "published_version": state.published_version}

    def create_knowledge_base(
        self, context: ToolContext, name: str, description: str, embedding: EmbeddingChoice
    ) -> dict[str, Any]:
        caller = self._admin(context)
        with _refusals():
            settings = KnowledgeBaseSettings(name=name, description=description, embedding=embedding)
            kb = self.knowledge.create(caller, settings)
        return {"id": str(kb.id), "name": kb.settings.name, "search": kb.search_mode.value}

    def attach_knowledge(
        self, context: ToolContext, app_id: AppId, knowledge_base_ids: Sequence[KnowledgeBaseId]
    ) -> dict[str, Any]:
        """Adds to the app's knowledge bases; keeps those it has and its retrieval settings."""
        caller = self._admin(context)
        _not_own(context, app_id)
        with _refusals():
            current = self.app_knowledge.get(caller, app_id)
            ids = (*current.knowledge_base_ids, *knowledge_base_ids)
            saved = self.app_knowledge.set(caller, app_id, replace(current, knowledge_base_ids=ids))
        return {"app_id": str(app_id), "knowledge_base_ids": [str(kb) for kb in saved.knowledge_base_ids]}

    # ---------- group C: always confirmed ----------

    def publish_prompt(self, context: ToolContext, app_id: AppId) -> dict[str, Any]:
        caller = self._admin(context)
        _not_own(context, app_id)
        with _refusals():
            state = self.prompts.publish(caller, app_id)
        return {"app_id": str(app_id), "published_version": state.published_version}

    def set_widget_access(self, context: ToolContext, app_id: AppId, access: WidgetAccess) -> dict[str, Any]:
        """Without `access.deployment_id` it changes the agent's only widget, or creates one, turned on unless
        `enabled` is false, when the agent has none (spec AC-02, item 10).
        """
        caller = self._admin(context)
        _not_own(context, app_id)
        with _refusals():
            widget = self._widget(caller, app_id, access.deployment_id)
            enabled, allowed_origins, anonymous_access = access.enabled, access.allowed_origins, access.anonymous_access
            created = widget is None
            if widget is None:
                widget = self.deployments.create(caller, app_id, DeploymentKind.WIDGET, NEW_WIDGET_NAME)
                enabled = True if enabled is None else enabled
            fields: set[str] = set()
            patch = DeploymentPatch(fields=frozenset())
            if enabled is not None:
                fields.add("enabled")
                patch = replace(patch, enabled=enabled)
            if allowed_origins is not None:
                fields.add("allowed_origins")
                patch = replace(patch, allowed_origins=tuple(allowed_origins))
            if anonymous_access is not None:
                fields.add("anonymous_enabled")
                patch = replace(patch, anonymous_enabled=anonymous_access)
            saved = self.deployments.update(caller, widget.id, replace(patch, fields=frozenset(fields)))
        return {**_deployment(saved), "created": created}

    # ---------- the key form ----------

    def provider_names(self) -> list[str]:
        """The installed model providers, for the key form; no I/O, so a question can be built from it."""
        return [p.manifest.name for p in self.providers.catalog.all()]

    # ---------- helpers ----------

    def _admin(self, context: ToolContext) -> AdminCaller:
        caller = self.callers.admin_of(context.workspace_id, context.run_id)
        if caller is None:
            raise AdminToolRefusedError(ToolErrorCode.ADMIN_TOOL_NOT_ALLOWED, NOT_ALLOWED)
        return caller

    def _app_summary(self, caller: AdminCaller, app: AppRecord, context: ToolContext) -> dict[str, Any]:
        readiness = self.readiness.check(caller, app.id)
        lacking = [c.code for c in readiness.checks if c.status in ("missing", "blocked")]
        return {
            "id": str(app.id),
            "name": app.settings.name,
            "ready": readiness.ready,
            "still_needs": lacking,
            "this_assistant": app.id == context.app_id,
        }

    def _prompt(self, caller: AdminCaller, app_id: AppId) -> dict[str, Any]:
        state = self.prompts.state(caller, app_id)
        published = state.history[0].content if state.history and state.published_version else None
        return {
            "draft": state.draft[:PROMPT_PREVIEW_CHARS],
            "published_version": state.published_version,
            "published": None if published is None else published[:PROMPT_PREVIEW_CHARS],
        }

    def _widget(
        self, caller: AdminCaller, app_id: AppId, deployment_id: DeploymentId | None
    ) -> DeploymentRecord | None:
        """The widget `deployment_id` names, else the agent's only widget; None when it has none.

        Refuses an id that is not a widget of this agent, and several widgets without an id (spec AC-02, item 11).
        """
        widgets = [d for d in self.deployments.list_by_app(caller, app_id) if d.kind is DeploymentKind.WIDGET]
        if deployment_id is not None:
            named = next((w for w in widgets if w.id == deployment_id), None)
            if named is None:
                raise AdminToolRefusedError(
                    ToolErrorCode.ADMIN_TOOL_FAILED, "This agent has no widget with that id. Nothing was changed."
                )
            return named
        if len(widgets) > 1:
            listed = ", ".join(f"{w.name} ({w.id})" for w in sorted(widgets, key=lambda w: w.created_at))
            raise AdminToolRefusedError(
                ToolErrorCode.ADMIN_TOOL_FAILED,
                f"This agent has several widgets: {listed}. Ask the admin which one, then pass its deployment_id.",
            )
        return widgets[0] if widgets else None


def _not_own(context: ToolContext, app_id: AppId) -> None:
    if app_id == context.app_id:
        raise AdminToolRefusedError(ToolErrorCode.ADMIN_TOOL_OWN_APP, OWN_APP)


@contextmanager
def _refusals() -> Generator[None]:
    """The use cases' errors, with the message the Admin UI shows."""
    try:
        yield
    except (AppsError, ProvidersError, KnowledgeError, DeploymentsError, QuotaReachedError) as error:
        raise AdminToolRefusedError(ToolErrorCode.ADMIN_TOOL_FAILED, error.message) from error


def _model(choice: ModelChoice) -> dict[str, str | None]:
    return {"provider": choice.provider, "model": choice.model}


def _deployment(d: DeploymentRecord) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "kind": d.kind.value,
        "name": d.name,
        "enabled": d.enabled,
        "allowed_origins": list(d.allowed_origins),
        "anonymous_access": d.anonymous_enabled,
    }


@dataclass(frozen=True, slots=True)
class ProviderKeyHandler:
    """The `provider_credential` secret handler: saves a provider key from the key form as the admin chatting.

    Implements `SecretHandler`. The key goes straight to `ProviderService.save_credentials`, encrypted as from the
    Admin UI; it is never returned or logged.
    """

    callers: AdminCallers
    providers: ProviderService

    def store(self, caller: ChatCaller, run: RunRecord, value: str, values: Mapping[str, Any]) -> str | None:
        del caller  # the admin is rebuilt from the run, as for every admin tool
        admin = self.callers.admin_of(run.owner.workspace_id, run.run_id)
        if admin is None:
            return ToolErrorCode.ADMIN_TOOL_NOT_ALLOWED.value
        try:
            self.providers.save_credentials(admin, str(values.get("provider", "")), {"api_key": value})
        except ProvidersError:
            return "invalid_credential"
        return None


class LateAdminTools:
    """The admin tools' service, given at startup: the tool catalog is built before the services it calls."""

    def __init__(self) -> None:
        self._service: AdminToolService | None = None

    def use(self, service: AdminToolService) -> None:
        self._service = service

    def __call__(self) -> AdminToolService:
        if self._service is None:
            raise RuntimeError("an admin tool was used before startup finished")
        return self._service
