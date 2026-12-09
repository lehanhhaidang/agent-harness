"""Readiness checks of an app (spec P2-08 example 3)."""

from dataclasses import replace
from uuid import uuid4

from enums.deployments import DeploymentKind
from libs.caller import AppId
from services.readiness.contracts import AppState, DeploymentState, KnowledgeState, RoleState, ToolState
from services.readiness.service import evaluate, tool_checks

APP = AppId(uuid4())
GUEST = RoleState(id="r-guest", name="guest", model_provider=None, model_name=None, published=True)
STAFF = RoleState(id="r-staff", name="staff", model_provider=None, model_name=None, published=False)
WIDGET = DeploymentState(
    id="d-widget",
    name="Website",
    kind=DeploymentKind.WIDGET,
    enabled=True,
    role_ids=frozenset({"r-guest"}),
    anonymous_ready=True,
    host_sign_in=False,
)
READY = AppState(
    app_id=APP,
    model_provider="openai",
    model_name="gpt-test",
    configured_providers=frozenset({"openai"}),
    roles=(GUEST,),
    knowledge=(KnowledgeState(id="kb", name="FAQ", reader_role_ids=frozenset({"r-guest"}), indexed=True),),
    deployments=(WIDGET,),
)


def failing(state: AppState) -> set[tuple[str, str, str]]:
    return {(c.code, c.status, c.subject.id) for c in evaluate(state).checks if c.status != "done"}


def test_a_complete_app_is_ready() -> None:
    result = evaluate(READY)

    assert result.ready
    assert {c.status for c in result.checks} == {"done"}


def test_unpublished_role_blocks_only_when_a_deployment_uses_it() -> None:
    unused = replace(READY, roles=(GUEST, STAFF))
    used = replace(unused, deployments=(replace(WIDGET, role_ids=frozenset({"r-guest", "r-staff"})),))

    assert evaluate(unused).ready
    assert failing(unused) == {("role_prompt_unpublished", "warning", "r-staff")}
    assert not evaluate(used).ready
    assert failing(used) == {
        ("role_prompt_unpublished", "blocked", "r-staff"),
        ("deployment_role_unready", "blocked", "d-widget"),
    }


def test_missing_model_or_unconfigured_provider() -> None:
    no_model = replace(READY, model_provider=None, model_name=None)
    unconfigured = replace(READY, configured_providers=frozenset())
    own_model = replace(no_model, roles=(replace(GUEST, model_provider="openai", model_name="gpt-role"),))

    assert ("model_missing", "missing", "r-guest") in failing(no_model)
    unconfigured_check = next(c for c in evaluate(unconfigured).checks if c.code == "model_missing")
    assert (unconfigured_check.status, unconfigured_check.fix) == ("missing", "/providers")
    assert evaluate(own_model).ready


def test_knowledge_warnings_do_not_block() -> None:
    state = replace(
        READY,
        knowledge=(KnowledgeState(id="kb", name="Internal", reader_role_ids=frozenset({"other"}), indexed=False),),
    )

    assert evaluate(state).ready
    assert failing(state) == {("knowledge_no_reader", "warning", "kb"), ("knowledge_not_indexed", "warning", "kb")}


def test_widget_without_an_entry_and_no_enabled_deployment() -> None:
    closed = replace(READY, deployments=(replace(WIDGET, anonymous_ready=False, host_sign_in=False),))
    off = replace(READY, deployments=(replace(WIDGET, enabled=False),))

    assert ("widget_no_entry", "blocked", "d-widget") in failing(closed)
    assert failing(off) == {("no_deployment", "missing", str(APP))}
    assert next(c.fix for c in evaluate(off).checks if c.code == "no_deployment") == f"/apps/{APP}/deployments"


def test_replaced_console_is_a_warning() -> None:
    console = DeploymentState(
        id="d-console",
        name="Admin console",
        kind=DeploymentKind.CONSOLE,
        enabled=False,
        role_ids=frozenset(),
        anonymous_ready=False,
        host_sign_in=False,
        replaced=True,
    )
    state = replace(READY, deployments=(WIDGET, console))

    assert evaluate(state).ready
    assert failing(state) == {("console_replaced", "warning", "d-console")}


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
        ("tool_blocked_for_all_roles", "warning"),
        ("tool_changed", "warning"),
        ("tool_nested_approval", "warning"),
    }
    assert evaluate(READY, odd).ready


def test_many_tools_are_a_warning() -> None:
    tools = tuple(tool(name=f"t{n}") for n in range(3))

    assert "many_tools" not in {c.code for c in tool_checks(APP, tools, 3)}
    assert tool_checks(APP, tools, 2)[-1].code == "many_tools"
