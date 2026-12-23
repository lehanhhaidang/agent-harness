"""Compute an app's readiness from its stored state (spec P2-08 example 3).

The checks read the same data the worker uses to refuse a run with `not_configured`: an app needs a published
prompt and a model whose provider is configured.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from enums.deployments import DeploymentKind
from enums.readiness import ReadinessCheckCode
from libs.caller import AdminCaller, AppId
from services.readiness.contracts import (
    AppState,
    CheckSubject,
    DeploymentState,
    Readiness,
    ReadinessCheck,
    ReadinessSource,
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
        checks = tool_checks(app_id, tools, self.tools.warn_above)
        if state.agent_driven_retrieval and not any(t.name == "search_knowledge" for t in tools):
            checks.append(
                ReadinessCheck(
                    ReadinessCheckCode.AGENT_DRIVEN_WITHOUT_KNOWLEDGE_TOOL,
                    "warning",
                    CheckSubject("app", str(app_id), ""),
                    f"/agents/{app_id}/tools",
                )
            )
        return evaluate(state, checks)


def tool_checks(app_id: AppId, tools: tuple[ToolState, ...], warn_above: int) -> list[ReadinessCheck]:
    """Checks of the app's enabled tools (spec P3-06, item 10)."""
    page = f"/agents/{app_id}/tools"
    checks: list[ReadinessCheck] = []
    for tool in tools:
        fix = f"{page}#{tool.name}"
        subject = CheckSubject("tool", tool.name, tool.name)
        checks.append(
            ReadinessCheck(ReadinessCheckCode.TOOL_UNAVAILABLE, "done" if tool.usable else "blocked", subject, fix)
        )
        for code, found in (
            (ReadinessCheckCode.TOOL_BLOCKED, tool.blocked_for_all),
            (ReadinessCheckCode.TOOL_CHANGED, tool.changed),
            (ReadinessCheckCode.TOOL_NESTED_APPROVAL, tool.nested_approval),
        ):
            if found:
                checks.append(ReadinessCheck(code, "warning", subject, fix))
    if len(tools) > warn_above:
        checks.append(
            ReadinessCheck(
                ReadinessCheckCode.MANY_TOOLS, "warning", CheckSubject("app", str(app_id), str(len(tools))), page
            )
        )
    return checks


def evaluate(state: AppState, tools: Sequence[ReadinessCheck] = ()) -> Readiness:
    base = f"/agents/{state.app_id}"
    app = CheckSubject("app", str(state.app_id), "")
    has_model = bool(state.model_provider and state.model_name and state.model_provider in state.configured_providers)
    checks: list[ReadinessCheck] = []
    if has_model:
        checks.append(ReadinessCheck(ReadinessCheckCode.MODEL_MISSING, "done", app, f"{base}/model"))
    else:
        fix = "/settings/providers" if state.model_provider else f"{base}/model"
        checks.append(ReadinessCheck(ReadinessCheckCode.MODEL_MISSING, "missing", app, fix))
    in_use = any(d.enabled for d in state.deployments)
    prompt_status = "done" if state.prompt_published else "blocked" if in_use else "warning"
    checks.append(ReadinessCheck(ReadinessCheckCode.PROMPT_UNPUBLISHED, prompt_status, app, f"{base}/prompt"))
    for kb in state.knowledge:
        subject = CheckSubject("knowledge_base", kb.id, kb.name)
        status = "done" if kb.indexed else "warning"
        checks.append(ReadinessCheck(ReadinessCheckCode.KNOWLEDGE_NOT_INDEXED, status, subject, f"/knowledge/{kb.id}"))
    for deployment in state.deployments:
        checks.extend(_deployment_checks(base, deployment))
    if not in_use:
        # A warning, not a failure: an agent used only in workflows or as a tool needs no deployment (spec AC-02).
        checks.append(ReadinessCheck(ReadinessCheckCode.NO_DEPLOYMENT, "warning", app, f"{base}/deployments"))
    checks.extend(tools)
    return Readiness(ready=not any(c.status in NOT_READY for c in checks), checks=tuple(checks))


def _deployment_checks(base: str, deployment: DeploymentState) -> list[ReadinessCheck]:
    if not deployment.enabled:
        return []
    subject = CheckSubject("deployment", deployment.id, deployment.name)
    fix = f"{base}/deployments/{deployment.id}"
    if deployment.kind is DeploymentKind.WIDGET:
        has_entry = deployment.anonymous_ready or deployment.host_sign_in
        return [ReadinessCheck(ReadinessCheckCode.WIDGET_NO_ENTRY, "done" if has_entry else "blocked", subject, fix)]
    if deployment.kind is DeploymentKind.CHANNEL:
        status = "blocked" if deployment.connection_broken else "done"
        return [ReadinessCheck(ReadinessCheckCode.CONNECTION_BROKEN, status, subject, fix)]
    return []
