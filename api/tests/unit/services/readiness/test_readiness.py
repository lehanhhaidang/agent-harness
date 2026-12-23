"""Readiness checks of an app (spec P2-08 example 3)."""

from dataclasses import replace
from uuid import uuid4

from enums.accounts import WorkspaceRole
from enums.deployments import DeploymentKind
from libs.caller import AccountId, AdminCaller, AppId, WorkspaceId
from services.readiness.contracts import AppState, DeploymentState, KnowledgeState, ToolState
from services.readiness.service import ReadinessService, evaluate, tool_checks

APP = AppId(uuid4())
WIDGET = DeploymentState(
    id="d-widget",
    name="Website",
    kind=DeploymentKind.WIDGET,
    enabled=True,
    anonymous_ready=True,
    host_sign_in=False,
)
READY = AppState(
    app_id=APP,
    model_provider="openai",
    model_name="gpt-test",
    configured_providers=frozenset({"openai"}),
    prompt_published=True,
    knowledge=(KnowledgeState(id="kb", name="FAQ", indexed=True),),
    deployments=(WIDGET,),
)


def failing(state: AppState) -> set[tuple[str, str, str]]:
    return {(c.code, c.status, c.subject.id) for c in evaluate(state).checks if c.status != "done"}


def test_a_complete_app_is_ready() -> None:
    result = evaluate(READY)

    assert result.ready
    assert {c.status for c in result.checks} == {"done"}


def test_an_unpublished_prompt_blocks_only_while_a_deployment_is_on() -> None:
    used = replace(READY, prompt_published=False)
    unused = replace(used, deployments=(replace(WIDGET, enabled=False),))

    assert not evaluate(used).ready
    assert failing(used) == {("prompt_unpublished", "blocked", str(APP))}
    assert ("prompt_unpublished", "warning", str(APP)) in failing(unused)
    fix = next(c.fix for c in evaluate(used).checks if c.code == "prompt_unpublished")
    assert fix == f"/agents/{APP}/prompt"


def test_missing_model_or_unconfigured_provider() -> None:
    no_model = replace(READY, model_provider=None, model_name=None)
    unconfigured = replace(READY, configured_providers=frozenset())

    assert ("model_missing", "missing", str(APP)) in failing(no_model)
    assert not evaluate(no_model).ready
    unconfigured_check = next(c for c in evaluate(unconfigured).checks if c.code == "model_missing")
    assert (unconfigured_check.status, unconfigured_check.fix) == ("missing", "/settings/providers")


def test_knowledge_warnings_do_not_block() -> None:
    state = replace(
        READY,
        knowledge=(KnowledgeState(id="kb", name="Internal", indexed=False),),
    )

    result = evaluate(state)
    assert result.ready
    assert failing(state) == {("knowledge_not_indexed", "warning", "kb")}
    check = next(c for c in result.checks if c.code == "knowledge_not_indexed")
    assert check.fix == "/knowledge/kb"


def test_widget_without_an_entry_and_no_enabled_deployment() -> None:
    closed = replace(READY, deployments=(replace(WIDGET, anonymous_ready=False, host_sign_in=False),))
    off = replace(READY, deployments=(replace(WIDGET, enabled=False),))
    none = replace(READY, deployments=())

    assert ("widget_no_entry", "blocked", "d-widget") in failing(closed)
    assert failing(off) == {("no_deployment", "warning", str(APP))}
    assert (evaluate(off).ready, evaluate(none).ready) == (True, True)
    assert next(c.fix for c in evaluate(off).checks if c.code == "no_deployment") == f"/agents/{APP}/deployments"


def tool(**changes: object) -> ToolState:
    usable = ToolState("shop__get", usable=True, blocked_for_all=False, changed=False, nested_approval=False)
    return replace(usable, **changes)  # pyrefly: ignore[bad-argument-type]


def test_a_tool_that_cannot_run_blocks_and_other_findings_warn() -> None:
    working = tool_checks(APP, (tool(),), 20)
    broken = tool_checks(APP, (tool(usable=False),), 20)
    odd = tool_checks(APP, (tool(blocked_for_all=True, changed=True, nested_approval=True),), 20)

    assert [(c.code, c.status) for c in working] == [("tool_unavailable", "done")]
    assert evaluate(READY, working).ready
    assert not evaluate(READY, broken).ready
    assert {(c.code, c.status) for c in odd[1:]} == {
        ("tool_blocked", "warning"),
        ("tool_changed", "warning"),
        ("tool_nested_approval", "warning"),
    }
    assert evaluate(READY, odd).ready


def test_many_tools_are_a_warning() -> None:
    tools = tuple(tool(name=f"t{n}") for n in range(3))

    assert "many_tools" not in {c.code for c in tool_checks(APP, tools, 3)}
    assert tool_checks(APP, tools, 2)[-1].code == "many_tools"


def test_channel_deployment_blocks_only_when_enabled_with_broken_connection() -> None:
    healthy = DeploymentState(
        id="d-chan",
        name="Telegram bot",
        kind=DeploymentKind.CHANNEL,
        enabled=True,
        anonymous_ready=False,
        host_sign_in=False,
        connection_broken=False,
    )
    broken = replace(healthy, connection_broken=True)
    disabled_broken = replace(broken, enabled=False)

    assert evaluate(replace(READY, deployments=(healthy,))).ready
    assert not evaluate(replace(READY, deployments=(broken,))).ready
    assert ("connection_broken", "blocked", "d-chan") in failing(replace(READY, deployments=(broken,)))
    assert evaluate(replace(READY, deployments=(disabled_broken,))).ready


def test_agent_driven_without_knowledge_tool_warns_and_links_to_tools() -> None:
    class _Source:
        def app_state(self, workspace_id: WorkspaceId, app_id: AppId) -> AppState:
            del workspace_id, app_id
            return replace(READY, agent_driven_retrieval=True)

    class _Tools:
        warn_above = 20

        def __init__(self, items: tuple[ToolState, ...]) -> None:
            self._items = items

        def of_app(self, workspace_id: WorkspaceId, app_id: AppId) -> tuple[ToolState, ...]:
            del workspace_id, app_id
            return self._items

    caller = AdminCaller(AccountId(APP), WorkspaceId(APP), WorkspaceRole.ADMIN)
    warned = ReadinessService(_Source(), _Tools(())).check(caller, APP)
    assert warned.ready
    check = next(c for c in warned.checks if c.code == "agent_driven_without_knowledge_tool")
    assert (check.status, check.fix) == ("warning", f"/agents/{APP}/tools")

    clean = ReadinessService(_Source(), _Tools((tool(name="search_knowledge"),))).check(caller, APP)
    assert "agent_driven_without_knowledge_tool" not in {c.code for c in clean.checks}
