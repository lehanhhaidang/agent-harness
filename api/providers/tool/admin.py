"""Admin tools: configure the workspace by chatting, as the owner or admin who chats (spec P4-02).

Each tool calls `AdminToolService`, which rebuilds the admin from the run and calls the Admin UI's own use case.
How much a call asks first is set by each tool's `admin` group and applied by the run's toolset:
- `READ` runs at once;
- `CHANGE` asks the person chatting unless the admin turned "Ask before changing" off for that tool;
- `SENSITIVE` always asks;
- `FORM` (`save_provider_key`) asks its own form, whose secret field never reaches the model.
Nothing here deletes, manages members, tools, policies, or keys, or reads a secret value.
"""

import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from enums.approvals import InputAction, InputKind
from enums.providers import FieldType
from enums.tools import AdminToolGroup, ToolErrorCode
from libs.caller import AppId, RoleId
from providers.tool.base import Handler, NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.admin_tools.contracts import ASK_BEFORE_CHANGING, AdminToolRefusedError
from services.admin_tools.service import AdminToolService
from services.apps.contracts import ModelChoice
from services.chat.contracts import InputAsk, ToolOutcome
from services.knowledge.contracts import EmbeddingChoice, KnowledgeBaseId
from services.providers.contracts import FormField
from services.tools.contracts import ToolContext, ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

PROVIDER_KEY_HANDLER = "provider_credential"
CONFIRM_SETTING = FormField(
    name=ASK_BEFORE_CHANGING,
    label="Ask before changing",
    type=FieldType.BOOLEAN,
    default="true",
    help="The person chatting confirms each change. Turn off to let the assistant make it at once.",
)


class NoArgs(ToolArguments):
    pass


class AppArgs(ToolArguments):
    app_id: UUID = Field(description="The agent's id, from workspace_overview.")


class CheckProviderArgs(ToolArguments):
    provider: str = Field(description="A provider name from workspace_overview.")
    model: str = Field(min_length=1, description="A model id of that provider to test with, such as gpt-4o-mini.")


class CreateAppArgs(ToolArguments):
    name: str = Field(min_length=1, max_length=100)
    provider: str | None = Field(default=None, description="The model provider; one whose key is saved.")
    model: str | None = Field(default=None, description="The model id, such as gpt-4o-mini.")


class UpdateAppArgs(ToolArguments):
    app_id: UUID
    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider: str | None = None
    model: str | None = None


class AddRoleArgs(ToolArguments):
    app_id: UUID
    name: str = Field(min_length=1, max_length=64, description="A short role name, such as staff or guest.")


class DraftArgs(ToolArguments):
    role_id: UUID
    content: str = Field(min_length=1, description="The whole system prompt of the role.")


class RoleArgs(ToolArguments):
    role_id: UUID


class CreateKnowledgeArgs(ToolArguments):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    embedding_provider: str | None = Field(
        default=None, description="Leave out to search by keywords only; set with embedding_model for hybrid search."
    )
    embedding_model: str | None = Field(default=None, description="Such as text-embedding-3-small.")


class AttachKnowledgeArgs(ToolArguments):
    app_id: UUID
    knowledge_base_ids: list[UUID] = Field(min_length=1, max_length=10)


class GrantArgs(ToolArguments):
    knowledge_base_id: UUID
    role_ids: list[UUID] = Field(min_length=1, max_length=20, description="Agent roles that may read it.")


class WidgetArgs(ToolArguments):
    app_id: UUID
    enabled: bool | None = Field(default=None, description="Turn the widget on or off.")
    allowed_origins: list[str] | None = Field(
        default=None, max_length=20, description="Every site that may embed it, such as https://shop.example.com."
    )
    anonymous_role: str | None = Field(
        default=None,
        description="The role visitors who do not sign in get; an empty string turns visitor access off.",
    )


class ProviderKeyArgs(ToolArguments):
    provider: str | None = Field(default=None, description="The provider to suggest in the form.")
    check_model: str | None = Field(
        default=None, description="A model id to test the key with once it is saved, such as gpt-4o-mini."
    )


def _spec(  # noqa: PLR0913 - one line per tool reads best
    name: str, label: str, group: AdminToolGroup, model_description: str, args: type[BaseModel], description: str = ""
) -> ToolSpec:
    return ToolSpec(
        name=name,
        label=label,
        description=description or model_description,
        model_description=model_description,
        parameters=schema_of(args),
        settings_schema=(CONFIRM_SETTING,) if group is AdminToolGroup.CHANGE else (),
        hints=ToolHints(read_only=group is AdminToolGroup.READ),
        admin=group,
    )


READ, CHANGE, SENSITIVE, FORM = (
    AdminToolGroup.READ,
    AdminToolGroup.CHANGE,
    AdminToolGroup.SENSITIVE,
    AdminToolGroup.FORM,
)
MANIFEST = ToolPluginManifest(
    name="admin",
    label="Workspace admin",
    description="Set up the workspace by chatting, as the admin who chats. Only in the Admin UI.",
    credential_schema=(),
    tools=(
        _spec(
            "workspace_overview",
            "Workspace overview",
            READ,
            "See the providers (whether a key is saved), the agents and what each still needs, and the knowledge "
            "bases. Start here.",
            NoArgs,
        ),
        _spec(
            "app_details",
            "Agent details",
            READ,
            "See an agent's settings, roles, prompts, knowledge, and channels.",
            AppArgs,
        ),
        _spec(
            "check_provider",
            "Check a provider",
            READ,
            "Test the saved key of a provider with a model.",
            CheckProviderArgs,
        ),
        _spec(
            "embed_snippet", "Embed snippet", READ, "Get the script tag that embeds an agent's chat widget.", AppArgs
        ),
        _spec(
            "create_app", "Create an agent", CHANGE, "Create a chatbot agent with a name and a model.", CreateAppArgs
        ),
        _spec("update_app", "Change an agent", CHANGE, "Change an agent's name or model.", UpdateAppArgs),
        _spec("add_role", "Add a role", CHANGE, "Add a role to an agent; each role has its own prompt.", AddRoleArgs),
        _spec(
            "save_prompt_draft",
            "Save a prompt draft",
            CHANGE,
            "Save a role's draft system prompt. Users see it only after publish_prompt.",
            DraftArgs,
        ),
        _spec(
            "create_knowledge_base",
            "Create a knowledge base",
            CHANGE,
            "Create an empty knowledge base. Nobody may read it until grant_knowledge_roles.",
            CreateKnowledgeArgs,
        ),
        _spec(
            "attach_knowledge",
            "Attach knowledge to an agent",
            CHANGE,
            "Let an agent search knowledge bases when it answers.",
            AttachKnowledgeArgs,
        ),
        _spec(
            "publish_prompt",
            "Publish a prompt",
            SENSITIVE,
            "Publish a role's draft prompt; its users get it at once.",
            RoleArgs,
        ),
        _spec(
            "grant_knowledge_roles",
            "Let roles read knowledge",
            SENSITIVE,
            "Let agent roles read a knowledge base. Roles that may read already keep that.",
            GrantArgs,
        ),
        _spec(
            "set_widget_access",
            "Change widget access",
            SENSITIVE,
            "Turn an agent's widget on or off, set the sites that may embed it, and visitor access.",
            WidgetArgs,
        ),
        _spec(
            "save_provider_key",
            "Save a provider key",
            FORM,
            "Ask the admin for a model provider and its API key in a secure form, then save it. You never see the "
            "key; never ask for it in the chat.",
            ProviderKeyArgs,
        ),
    ),
)
ADMIN_TOOL_NAMES = frozenset(spec.name for spec in MANIFEST.tools)

type Action = Callable[[AdminToolService, ToolContext, Any], dict[str, Any]]


def _model(provider: str | None, model: str | None) -> ModelChoice | None:
    return None if provider is None and model is None else ModelChoice(provider=provider, model=model)


ACTIONS: dict[str, tuple[type[ToolArguments], Action]] = {
    "workspace_overview": (NoArgs, lambda s, c, _: s.workspace_overview(c)),
    "app_details": (AppArgs, lambda s, c, a: s.app_details(c, AppId(a.app_id))),
    "check_provider": (CheckProviderArgs, lambda s, c, a: s.check_provider(c, a.provider, a.model)),
    "embed_snippet": (AppArgs, lambda s, c, a: s.embed_snippet(c, AppId(a.app_id))),
    "create_app": (
        CreateAppArgs,
        lambda s, c, a: s.create_app(c, a.name, _model(a.provider, a.model) or ModelChoice()),
    ),
    "update_app": (
        UpdateAppArgs,
        lambda s, c, a: s.update_app(c, AppId(a.app_id), a.name, _model(a.provider, a.model)),
    ),
    "add_role": (AddRoleArgs, lambda s, c, a: s.add_role(c, AppId(a.app_id), a.name)),
    "save_prompt_draft": (DraftArgs, lambda s, c, a: s.save_prompt_draft(c, RoleId(a.role_id), a.content)),
    "create_knowledge_base": (
        CreateKnowledgeArgs,
        lambda s, c, a: s.create_knowledge_base(
            c, a.name, a.description, EmbeddingChoice(a.embedding_provider, a.embedding_model)
        ),
    ),
    "attach_knowledge": (
        AttachKnowledgeArgs,
        lambda s, c, a: s.attach_knowledge(c, AppId(a.app_id), [KnowledgeBaseId(k) for k in a.knowledge_base_ids]),
    ),
    "publish_prompt": (RoleArgs, lambda s, c, a: s.publish_prompt(c, RoleId(a.role_id))),
    "grant_knowledge_roles": (
        GrantArgs,
        lambda s, c, a: s.grant_knowledge_roles(
            c, KnowledgeBaseId(a.knowledge_base_id), [RoleId(r) for r in a.role_ids]
        ),
    ),
    "set_widget_access": (
        WidgetArgs,
        lambda s, c, a: s.set_widget_access(c, AppId(a.app_id), a.enabled, a.allowed_origins, a.anonymous_role),
    ),
}


class AdminToolPlugin(NativeToolPlugin):
    """`admin` returns the service once startup finished."""

    def __init__(self, admin: Callable[[], AdminToolService]) -> None:
        self._admin = admin
        handlers: dict[str, Handler] = {name: self._handler(name) for name in ACTIONS}
        handlers["save_provider_key"] = self._key_saved
        super().__init__(MANIFEST, handlers, {"save_provider_key": self._key_form})

    def _handler(self, name: str) -> Handler:
        model, action = ACTIONS[name]

        def handle(invocation: ToolInvocation) -> ToolOutcome:
            args = parse_arguments(model, invocation.call.arguments)
            if isinstance(args, ToolOutcome):
                return args
            try:
                result = action(self._admin(), invocation.context, args)
            except AdminToolRefusedError as refused:
                return ToolOutcome.error(refused.code, refused.message)
            return ToolOutcome.ok(json.dumps(result, ensure_ascii=False))

        return handle

    def _key_form(self, invocation: ToolInvocation) -> InputAsk | ToolOutcome | None:
        """The form with a secret field, once; None after the admin answered it."""
        if invocation.call.answer is not None:
            return None
        args = parse_arguments(ProviderKeyArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        names = self._admin().provider_names()
        provider: dict[str, Any] = {"type": "string", "title": "Provider", "enum": names}
        if args.provider in names:
            provider["default"] = args.provider
        key = {"type": "string", "format": "secret", "handler": PROVIDER_KEY_HANDLER, "title": "API key"}
        schema = {
            "type": "object",
            "properties": {"provider": provider, "api_key": key},
            "required": ["provider", "api_key"],
        }
        message = "Choose the model provider and enter its API key. The key goes straight to the server."
        return InputAsk(InputKind.FORM, message, schema=schema)

    def _key_saved(self, invocation: ToolInvocation) -> ToolOutcome:
        """Runs after the form: the handler already saved the key, or the admin declined."""
        answer = invocation.call.answer
        if answer is None:
            return ToolOutcome.error(ToolErrorCode.INVALID_INPUT_REQUEST, "A key can only be entered in a chat.")
        if answer.action is not InputAction.ACCEPT or answer.content is None:
            return ToolOutcome.ok(json.dumps({"saved": False, "action": answer.action.value}))
        provider = str(answer.content.get("provider", ""))
        result: dict[str, Any] = {"saved": True, "provider": provider}
        args = parse_arguments(ProviderKeyArgs, invocation.call.arguments)
        if not isinstance(args, ToolOutcome) and args.check_model:
            try:
                result["check"] = self._admin().check_provider(invocation.context, provider, args.check_model)
            except AdminToolRefusedError as refused:
                result["check"] = {"ok": False, "problem": refused.message}
        return ToolOutcome.ok(json.dumps(result, ensure_ascii=False))
