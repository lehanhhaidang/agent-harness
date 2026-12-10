"""Compute an app's readiness from its stored state (spec P2-08 example 3).

The checks read the same data the worker uses to refuse a run with `not_configured`: a role needs a published
prompt and an effective model (its own, else the app's) whose provider is configured.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from enums.deployments import DeploymentKind
from libs.caller import AdminCaller, AppId
from services.readiness.contracts import (
    AppState,
    CheckSubject,
    DeploymentState,
    Readiness,
    ReadinessCheck,
    ReadinessSource,
    RoleState,
    ToolState,
    ToolStates,
)

NOT_READY = frozenset({"missing", "blocked"})


@dataclass(frozen=True, slots=True)
class ReadinessService:
    source: ReadinessSource
    tools: ToolStates

    def check(self, caller: AdminCaller, app_id: AppId) -> Readiness:
        state = self.source.app_state(caller.workspace_id, app_id)
        tools = self.tools.of_app(caller.workspace_id, app_id)
        return evaluate(state, tool_checks(app_id, tools, self.tools.warn_above))


def tool_checks(app_id: AppId, tools: tuple[ToolState, ...], warn_above: int) -> list[ReadinessCheck]:
    """Checks of the app's enabled tools (spec P3-06, item 10)."""
    page = f"/apps/{app_id}/tools"
    checks: list[ReadinessCheck] = []
    for tool in tools:
        fix = f"{page}#{tool.name}"
        subject = CheckSubject("tool", tool.name, tool.name)
        checks.append(ReadinessCheck("tool_unavailable", "done" if tool.usable else "blocked", subject, fix))
        for code, found in (
            ("tool_blocked_for_all_roles", tool.blocked_for_all),
            ("tool_changed", tool.changed),
            ("tool_nested_approval", tool.nested_approval),
        ):
            if found:
                checks.append(ReadinessCheck(code, "warning", subject, fix))
    if len(tools) > warn_above:
        checks.append(ReadinessCheck("many_tools", "warning", CheckSubject("app", str(app_id), str(len(tools))), page))
    return checks


def evaluate(state: AppState, tools: Sequence[ReadinessCheck] = ()) -> Readiness:
    base = f"/apps/{state.app_id}"
    used_roles = frozenset().union(*(d.role_ids for d in state.deployments if d.enabled))
    role_ok = {role.id: _has_model(state, role) and role.published for role in state.roles}
    checks: list[ReadinessCheck] = []
    for role in state.roles:
        subject = CheckSubject("role", role.id, role.name)
        if _has_model(state, role):
            checks.append(ReadinessCheck("model_missing", "done", subject, f"{base}/model"))
        else:
            fix = "/providers" if _model_of(state, role)[0] else f"{base}/model"
            checks.append(ReadinessCheck("model_missing", "missing", subject, fix))
        prompt_status = "done" if role.published else "blocked" if role.id in used_roles else "warning"
        checks.append(ReadinessCheck("role_prompt_unpublished", prompt_status, subject, f"{base}/roles"))
    app_role_ids = frozenset(role.id for role in state.roles)
    for kb in state.knowledge:
        subject = CheckSubject("knowledge_base", kb.id, kb.name)
        readable = bool(kb.reader_role_ids & app_role_ids)
        checks.extend(
            (
                ReadinessCheck("knowledge_no_reader", "done" if readable else "warning", subject, f"{base}/knowledge"),
                ReadinessCheck(
                    "knowledge_not_indexed", "done" if kb.indexed else "warning", subject, f"{base}/knowledge"
                ),
            )
        )
    for deployment in state.deployments:
        checks.extend(_deployment_checks(base, deployment, role_ok))
    if not any(d.enabled for d in state.deployments):
        checks.append(
            ReadinessCheck(
                "no_deployment", "missing", CheckSubject("app", str(state.app_id), ""), f"{base}/deployments"
            )
        )
    checks.extend(tools)
    return Readiness(ready=not any(c.status in NOT_READY for c in checks), checks=tuple(checks))


def _deployment_checks(base: str, deployment: DeploymentState, role_ok: dict[str, bool]) -> list[ReadinessCheck]:
    subject = CheckSubject("deployment", deployment.id, deployment.name)
    fix = f"{base}/deployments/{deployment.id}"
    checks: list[ReadinessCheck] = []
    if deployment.kind is DeploymentKind.CONSOLE and deployment.replaced:
        checks.append(ReadinessCheck("console_replaced", "warning", subject, fix))
    if not deployment.enabled:
        return checks
    unready = any(not role_ok.get(role_id, False) for role_id in deployment.role_ids)
    checks.append(ReadinessCheck("deployment_role_unready", "blocked" if unready else "done", subject, fix))
    if deployment.kind is DeploymentKind.WIDGET:
        has_entry = deployment.anonymous_ready or deployment.host_sign_in
        checks.append(ReadinessCheck("widget_no_entry", "done" if has_entry else "blocked", subject, fix))
    return checks


def _model_of(state: AppState, role: RoleState) -> tuple[str | None, str | None]:
    if role.model_provider and role.model_name:
        return role.model_provider, role.model_name
    return state.model_provider, state.model_name


def _has_model(state: AppState, role: RoleState) -> bool:
    provider, model = _model_of(state, role)
    return bool(provider and model and provider in state.configured_providers)
