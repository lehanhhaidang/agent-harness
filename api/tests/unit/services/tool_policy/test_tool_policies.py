"""Attaching tools, role modes, and the toolset of a run (spec P3-06)."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from domain.tools.policy import ApprovalCondition, ApprovalRule, RoleMode
from enums.accounts import WorkspaceRole
from enums.chat import MessageStatus
from enums.mcp import McpFailure
from enums.providers import FieldType
from enums.tool_policy import RuleMatch, RuleOperator, ToolApprover, ToolMode
from enums.tools import ToolSource
from libs.caller import AccountId, AdminCaller, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from libs.rate_limits import RateDecision, RateRule
from providers.registry import ToolCatalog
from services.chat.contracts import ConversationId, Owner, RunId, RunRecord, RunTool, ToolCall, ToolNotice, ToolOutcome
from services.mcp.contracts import McpConnectionError
from services.providers.contracts import FormField
from services.providers.credentials import mask_secret
from services.retrieval.contracts import Requester
from services.tool_calls.ledger import ToolLedger
from services.tool_policy.contracts import (
    AppRoleInfo,
    AppToolLimitError,
    AttachedTool,
    AttachmentInput,
    EndUserApprovalNeedsIdentityError,
    InvalidConditionError,
    InvalidToolPolicyError,
    PolicyLimits,
    ToolAlreadyAttachedError,
    ToolNotAttachedError,
    ToolNotAvailableError,
    ToolUse,
)
from services.tool_policy.run import RunToolsetService
from services.tool_policy.service import AppToolStates, ToolPolicyService
from services.tools.app_tools import AppToolId, AppToolRecord
from services.tools.contracts import (
    InvalidToolSettingsError,
    ToolContext,
    ToolDefinition,
    ToolHints,
    ToolPluginManifest,
    ToolSpec,
)
from services.tools.service import ToolService
from tests.fakes.audit import MemoryExecutions
from tests.fakes.providers import InMemoryCredentialStore
from tests.fakes.tools import KEYED, OPEN, VALID_KEY, RecordingToolPlugin
from tests.unit.services.mcp.test_mcp_services import Harness as McpHarness

APP, OTHER_APP = AppId(uuid4()), AppId(uuid4())
STAFF, ADMIN, GUEST = RoleId(uuid4()), RoleId(uuid4()), RoleId(uuid4())
ROLES = (AppRoleInfo(STAFF, "staff", False), AppRoleInfo(ADMIN, "admin", False), AppRoleInfo(GUEST, "guest", True))
ALLOW, APPROVAL, BLOCKED = (RoleMode(m) for m in (ToolMode.ALLOW, ToolMode.APPROVAL, ToolMode.BLOCKED))
HTTP = ToolPluginManifest(
    name="http",
    label="HTTP",
    description="Calls hosts.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="call_host",
            label="Call",
            description="Call.",
            model_description="Call a host.",
            parameters={"type": "object", "properties": {"amount": {"type": "number"}}},
            settings_schema=(
                FormField(name="allowed_hosts", label="Hosts", type=FieldType.TEXT, required=True),
                FormField(name="headers", label="Headers", type=FieldType.SECRET),
            ),
            hints=ToolHints(read_only=True),
        ),
    ),
)


class MemoryPolicyStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[AppId, str], AttachedTool] = {}
        self.calls: dict[AppId, int | None] = {}

    def roles(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AppRoleInfo, ...]:
        return ROLES

    def list(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[AttachedTool, ...]:
        return tuple(a for (app, _), a in self.rows.items() if app == app_id and a.workspace_id == workspace_id)

    def uses(self, workspace_id: WorkspaceId) -> tuple[ToolUse, ...]:
        mine = (a for a in self.rows.values() if a.workspace_id == workspace_id)
        return tuple(ToolUse(a.tool, a.source, a.source_id, a.app_id, "app") for a in mine)

    def get(self, workspace_id: WorkspaceId, app_id: AppId, tool: str) -> AttachedTool:
        if (app_id, tool) not in self.rows:
            raise ToolNotAttachedError
        return self.rows[app_id, tool]

    def create(self, attached: AttachedTool, max_tools: int) -> None:
        if (attached.app_id, attached.tool) in self.rows:
            raise ToolAlreadyAttachedError
        if len(self.rows) >= max_tools:
            raise AppToolLimitError
        self.rows[attached.app_id, attached.tool] = attached

    def save(self, attached: AttachedTool) -> None:
        self.rows[attached.app_id, attached.tool] = attached

    def delete(self, workspace_id: WorkspaceId, app_id: AppId, tool: str) -> None:
        self.rows.pop((app_id, tool), None)

    def max_tool_calls(self, workspace_id: WorkspaceId, app_id: AppId) -> int | None:
        return self.calls.get(app_id)

    def shows_activity(self, workspace_id: WorkspaceId, app_id: AppId) -> bool:
        return True

    def set_max_tool_calls(self, workspace_id: WorkspaceId, app_id: AppId, value: int | None) -> None:
        self.calls[app_id] = value


@dataclass
class WorkspaceTools:
    """`CustomTools` with definitions a test can change."""

    offered: list[ToolDefinition] = field(default_factory=list)

    def definitions(self, workspace_id: WorkspaceId) -> Sequence[ToolDefinition]:
        return self.offered

    def run_tool(self, tool: str, context: ToolContext) -> RunTool | None:
        found = next((d for d in self.offered if d.name == tool), None)
        if found is None:
            return None
        return RunTool(found.name, found.description, found.parameters, lambda _call: ToolOutcome.ok("custom"))


class AppTools:
    def __init__(self, *records: AppToolRecord) -> None:
        self.records = list(records)

    def list(self, workspace_id: WorkspaceId) -> list[AppToolRecord]:
        return self.records


@dataclass
class CountingLimiter:
    used: dict[str, int] = field(default_factory=dict)

    def hit(self, rules: Sequence[RateRule]) -> RateDecision:
        for rule in rules:
            self.used[rule.key] = self.used.get(rule.key, 0) + 1
            if self.used[rule.key] > rule.limit:
                return RateDecision(False, 42)
        return RateDecision(True)


def imported(description: str = "Get an order.", plugin: str = "import-1", **hints: bool) -> ToolDefinition:
    parameters = {"type": "object", "properties": {"id": {"type": "string"}}}
    return ToolDefinition("shop__get", description, parameters, ToolSource.OPENAPI, plugin, ToolHints(**hints))


class Harness:
    def __init__(self, limits: PolicyLimits | None = None) -> None:
        self.mcp = McpHarness()
        self.admin: AdminCaller = self.mcp.admin
        self.keyed, self.open, self.http = (RecordingToolPlugin(m) for m in (KEYED, OPEN, HTTP))
        self.custom = WorkspaceTools()
        self.store = MemoryPolicyStore()
        self.app_tools = AppTools()
        self.limiter = CountingLimiter()
        self.executions = MemoryExecutions()
        self.tools = ToolService(
            catalog=ToolCatalog([self.keyed, self.open, self.http]),
            store=InMemoryCredentialStore(),
            cipher=AesGcmCredentialCipher(b"t" * 32),
            custom=(self.custom, self.mcp.tools),
        )
        self.service = ToolPolicyService(
            store=self.store,
            tools=self.tools,
            app_tools=self.app_tools,  # pyrefly: ignore[bad-argument-type]
            cipher=AesGcmCredentialCipher(b"p" * 32),
            audit=self.mcp.audit,
            new_id=uuid4,
            limits=limits or PolicyLimits(),
        )
        self.toolsets = RunToolsetService(self.service, self.mcp.tools, self.limiter, ToolLedger(self.executions))

    def attach(self, tool: str, app: AppId = APP, **data: Any):
        return self.service.attach(self.admin, app, tool, AttachmentInput(**data))

    def edit(self, tool: str, **data: Any):
        return self.service.edit(self.admin, APP, tool, AttachmentInput(**data))

    def run(self, *roles: RoleId, end_user: EndUserId | None = None) -> RunRecord:
        owner = Owner(self.admin.workspace_id, APP, DeploymentId(uuid4()), end_user or EndUserId(uuid4()))
        return RunRecord(
            RunId(uuid4()), ConversationId(uuid4()), owner, "staff", roles, "Q", {}, MessageStatus.RUNNING, "", None
        )

    def offered(self, *roles: RoleId) -> tuple[list[str], list[ToolNotice]]:
        with self.toolsets.open(self.run(*roles), Requester(role_ids=roles)) as toolset:
            return sorted(t.name for t in toolset.tools), list(toolset.notices)


@pytest.fixture
def app() -> Harness:
    return Harness()


def amount_over(limit: float) -> RoleMode:
    rule = ApprovalRule("amount", RuleOperator.GREATER, limit)
    return RoleMode(ToolMode.APPROVAL, ApprovalCondition(RuleMatch.ANY, (rule,)))


# ---------- attaching ----------


def test_attaching_suggests_modes_from_the_hints(app) -> None:
    app.custom.offered = [imported(), replace(imported(read_only=True), name="shop__list")]

    read_only = app.attach("call_host", settings={"allowed_hosts": "a.example"})
    destructive, unknown, listed = (app.attach(t) for t in ("open_echo", "shop__get", "shop__list"))

    assert read_only.attached.modes == {STAFF: ALLOW, ADMIN: ALLOW, GUEST: BLOCKED}
    for view in (destructive, unknown):
        assert view.attached.modes == {STAFF: APPROVAL, ADMIN: APPROVAL, GUEST: BLOCKED}
    assert listed.attached.modes[STAFF] == ALLOW
    assert destructive.attached.approver is ToolApprover.ADMIN


def test_modes_sent_with_the_attachment_win_over_the_suggestion(app) -> None:
    view = app.attach("open_echo", modes={STAFF: ALLOW})

    assert view.attached.modes == {STAFF: ALLOW, ADMIN: APPROVAL, GUEST: BLOCKED}


def test_only_available_tools_can_be_attached_and_only_once(app) -> None:
    app.mcp.add()
    for missing in ("nope", "crm__create_ticket"):
        with pytest.raises(ToolNotAvailableError):
            app.attach(missing)
    app.attach("open_echo")
    with pytest.raises(ToolAlreadyAttachedError):
        app.attach("open_echo")


def test_an_app_has_a_limit_of_tools() -> None:
    app = Harness(PolicyLimits(max_tools_per_app=1))
    app.attach("open_echo")

    with pytest.raises(AppToolLimitError):
        app.attach("keyed_lookup", settings={"mode": "a"})


def test_settings_are_validated_encrypted_and_masked(app) -> None:
    with pytest.raises(InvalidToolSettingsError):
        app.attach("call_host")
    with pytest.raises(InvalidToolSettingsError):
        app.attach("open_echo", settings={"anything": "x"})

    view = app.attach("call_host", settings={"allowed_hosts": "a.example", "headers": "X-Key: 1234567890"})

    masked = mask_secret("X-Key: 1234567890")
    assert view.settings == {"allowed_hosts": "a.example", "headers": masked}
    assert "1234567890" not in (view.attached.encrypted_settings or "")
    app.edit("call_host", settings={"allowed_hosts": "b.example", "headers": masked})
    with app.toolsets.open(app.run(STAFF), Requester(role_ids=(STAFF,))) as toolset:
        toolset.tools[0].invoke(ToolCall("c1", {}))
    assert dict(app.http.invocations[0].settings) == {"allowed_hosts": "b.example", "headers": "X-Key: 1234567890"}


def test_editing_changes_only_the_sent_fields(app) -> None:
    app.attach("open_echo", display_label="Echo", timeout_seconds=10, calls_per_minute=5)

    view = app.edit("open_echo", modes={ADMIN: ALLOW}, timeout_seconds=None)

    attached = view.attached
    assert (attached.display_label, attached.timeout_seconds, attached.calls_per_minute) == ("Echo", None, 5)
    assert attached.modes == {STAFF: APPROVAL, ADMIN: ALLOW, GUEST: BLOCKED}


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"modes": {RoleId(uuid4()): ALLOW}}, InvalidToolPolicyError),
        ({"modes": {STAFF: RoleMode(ToolMode.ALLOW, amount_over(1).condition)}}, InvalidConditionError),
        ({"modes": {STAFF: amount_over(1)}}, InvalidConditionError),
        ({"timeout_seconds": 31}, InvalidToolPolicyError),
        ({"approver": ToolApprover.END_USER, "modes": {GUEST: APPROVAL}}, EndUserApprovalNeedsIdentityError),
    ],
)
def test_invalid_policies_are_refused(app, data, error) -> None:
    app.custom.offered = [imported()]

    with pytest.raises(error):
        app.attach("shop__get", **data)


def test_calls_per_minute_stay_under_the_operators_ceiling() -> None:
    app = Harness(PolicyLimits(calls_per_minute=10))

    with pytest.raises(InvalidToolPolicyError):
        app.attach("open_echo", calls_per_minute=11)
    assert app.attach("open_echo", calls_per_minute=10).attached.calls_per_minute == 10


def hr_tool(app: Harness) -> AppToolRecord:
    record = AppToolRecord(
        id=AppToolId(uuid4()),
        workspace_id=app.admin.workspace_id,
        app_id=OTHER_APP,
        app_name="HR",
        run_as_role_id=STAFF,
        role_name="staff",
        deployment_id=DeploymentId(uuid4()),
        end_user_id=EndUserId(uuid4()),
        name="app__hr",
        label="HR",
        description="Ask HR.",
    )
    definition = ToolDefinition("app__hr", "Ask HR.", {"type": "object"}, ToolSource.APP, str(record.id), ToolHints())
    app.app_tools.records.append(record)
    app.custom.offered.append(definition)
    return record


def test_an_app_as_a_tool_may_take_as_long_as_a_run_and_is_suggested_as_harmless(app) -> None:
    hr_tool(app)

    view = app.attach("app__hr", timeout_seconds=300)

    assert view.attached.modes[STAFF] == ALLOW
    assert view.warnings == ()
    with pytest.raises(InvalidToolPolicyError):
        app.edit("app__hr", timeout_seconds=301)


def test_attaching_an_app_warns_about_approvals_inside_it(app) -> None:
    hr_tool(app)
    app.attach("open_echo", app=OTHER_APP)

    assert app.attach("app__hr").warnings == ("nested_approval_refused",)


def test_available_tools_come_with_suggestions_and_what_they_lack(app) -> None:
    app.attach("open_echo")

    found = {t.definition.name: t for t in app.service.available(app.admin, APP)}

    assert found["open_echo"].attached
    assert (found["keyed_lookup"].attached, found["keyed_lookup"].unavailable) == (False, "missing_credentials")
    assert found["call_host"].suggested_modes[GUEST] == BLOCKED


# ---------- the toolset of a run ----------


def test_the_model_only_gets_tools_the_callers_roles_may_use(app) -> None:
    app.attach("open_echo", modes={STAFF: ALLOW, ADMIN: BLOCKED})
    app.attach("call_host", settings={"allowed_hosts": "a"}, modes={STAFF: BLOCKED, ADMIN: ALLOW}, enabled=False)
    app.attach("keyed_lookup", settings={"mode": "a"}, modes={STAFF: BLOCKED})

    assert app.offered(STAFF) == (["open_echo"], [])
    assert app.offered(ADMIN, STAFF)[0] == ["open_echo"]
    assert app.offered(GUEST) == ([], [])
    assert app.offered() == ([], [])
    assert app.offered(RoleId(uuid4())) == ([], [])


def test_approval_rules_of_every_role_are_combined(app) -> None:
    app.attach("call_host", settings={"allowed_hosts": "a"}, modes={STAFF: amount_over(100), ADMIN: ALLOW})

    with app.toolsets.open(app.run(STAFF), Requester(role_ids=(STAFF,))) as toolset:
        needs_approval = toolset.tools[0].needs_approval
        assert needs_approval is not None
        assert [needs_approval(a) for a in ({"amount": 5}, {"amount": 500}, {})] == [False, True, True]
    with app.toolsets.open(app.run(STAFF, ADMIN), Requester(role_ids=(STAFF, ADMIN))) as toolset:
        assert toolset.tools[0].needs_approval is None


def test_tools_that_cannot_run_are_left_out_and_noted(app) -> None:
    app.custom.offered = [imported(read_only=True)]
    app.tools.save_credentials(app.admin, "keyed", {"api_key": VALID_KEY})
    app.attach("keyed_lookup", settings={"mode": "a"})
    app.attach("shop__get")
    assert app.offered(STAFF) == (["keyed_lookup", "shop__get"], [])

    app.tools.delete_credentials(app.admin, "keyed")
    app.custom.offered = []

    assert app.offered(STAFF) == (
        [],
        [ToolNotice("missing_credentials", "keyed_lookup"), ToolNotice("removed", "shop__get")],
    )


def test_another_tool_that_takes_over_the_name_is_not_used(app) -> None:
    app.custom.offered = [imported(read_only=True)]
    app.attach("shop__get")

    app.custom.offered = [imported(read_only=True, plugin="import-2")]

    assert app.offered(STAFF) == ([], [ToolNotice("removed", "shop__get")])


def test_mcp_tools_share_the_runs_session_and_drop_out_when_changed_or_unreachable(app) -> None:
    app.mcp.approved("create_ticket", "search")
    app.attach("crm__create_ticket", modes={STAFF: ALLOW})
    app.attach("crm__search")

    with app.toolsets.open(app.run(STAFF), Requester(role_ids=(STAFF,))) as toolset:
        assert sorted(t.name for t in toolset.tools) == ["crm__create_ticket", "crm__search"]
        assert app.mcp.connector.open_now == 1
    assert app.mcp.connector.open_now == 0

    app.mcp.connector.session.definitions[0]["description"] = "changed"
    assert app.offered(STAFF) == (["crm__search"], [])
    assert app.offered(STAFF) == (["crm__search"], [ToolNotice("not_approved", "crm__create_ticket")])

    app.mcp.connector.failures = [McpConnectionError(McpFailure.HANDSHAKE, "down")]
    assert ToolNotice("mcp_unavailable", "crm") in app.offered(STAFF)[1]


def test_calls_are_limited_per_end_user(app) -> None:
    app.attach("open_echo", modes={STAFF: ALLOW}, calls_per_minute=2)
    an, binh = EndUserId(uuid4()), EndUserId(uuid4())

    def call(end_user: EndUserId) -> ToolOutcome:
        with app.toolsets.open(app.run(STAFF, end_user=end_user), Requester(role_ids=(STAFF,))) as toolset:
            return toolset.tools[0].invoke(ToolCall("c", {}))

    assert [call(an).error_code for _ in range(3)] == [None, None, "tool_rate_limited"]
    assert "42 seconds" in call(an).text
    assert call(binh).error_code is None
    assert len(app.open.invocations) == 3


def test_the_attachments_timeout_replaces_the_tools_own(app) -> None:
    app.mcp.approved("search")
    app.attach("crm__search")
    app.attach("open_echo", modes={STAFF: ALLOW}, timeout_seconds=7)

    with app.toolsets.open(app.run(STAFF), Requester(role_ids=(STAFF,))) as toolset:
        assert {t.name: t.timeout_seconds for t in toolset.tools} == {"open_echo": 7, "crm__search": 30}


def test_tool_calls_per_run_are_set_per_app_under_the_ceiling(app) -> None:
    app.attach("open_echo", modes={STAFF: ALLOW})

    assert app.service.overview(app.admin, APP).max_tool_calls == 10
    assert app.service.set_max_tool_calls(app.admin, APP, 3).max_tool_calls == 3
    with pytest.raises(InvalidToolPolicyError):
        app.service.set_max_tool_calls(app.admin, APP, 11)
    with app.toolsets.open(app.run(STAFF), Requester(role_ids=(STAFF,))) as toolset:
        assert toolset.max_tool_calls == 3


# ---------- changes and readiness ----------


def test_a_changed_import_is_flagged_until_the_attachment_is_saved_again(app) -> None:
    app.custom.offered = [imported(read_only=True)]
    app.attach("shop__get")
    app.custom.offered = [imported("Now does something else.", read_only=True)]

    [view] = app.service.overview(app.admin, APP).tools
    assert (view.changed, view.unavailable) == (True, None)
    assert app.offered(STAFF)[0] == ["shop__get"]
    assert not app.edit("shop__get", enabled=True).changed


def test_readiness_sees_only_enabled_tools(app) -> None:
    app.attach("keyed_lookup", settings={"mode": "a"}, modes={STAFF: BLOCKED, ADMIN: BLOCKED})
    app.attach("open_echo", enabled=False)

    [state] = AppToolStates(app.service).of_app(app.admin.workspace_id, APP)

    assert (state.name, state.usable, state.blocked_for_all) == ("keyed_lookup", False, True)


def test_members_of_another_workspace_see_nothing(app) -> None:
    app.attach("open_echo")
    stranger = AdminCaller(AccountId(uuid4()), WorkspaceId(uuid4()), WorkspaceRole.OWNER)

    assert app.service.overview(stranger, APP).tools == ()
