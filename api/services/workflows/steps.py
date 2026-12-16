"""What each node does when it runs (spec P4-05, items 4-9)."""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from domain.workflows.graph import FALSE, OUT, TRUE
from domain.workflows.values import (
    Scope,
    VariableMissingError,
    all_or_any,
    as_list,
    as_text,
    evaluate_rule,
    fill,
    resolve,
)
from enums.workflows import NodeType
from libs.caller import WorkspaceId
from services.workflows.run_contracts import (
    NodeFailedError,
    NodeResult,
    RunLimits,
    WorkflowKnowledge,
    WorkflowModels,
    WorkflowRunId,
    WorkflowTools,
)

FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Step:
    """One node, or one item of a For-each, about to run."""

    workspace_id: WorkspaceId
    run_id: WorkflowRunId
    key: str
    """The node key; for a For-each item, `<key>:<index>`."""
    kind: NodeType
    settings: Mapping[str, Any]
    scope: Scope
    attempt: int = 1


@dataclass(frozen=True, slots=True)
class StepTools:
    """What steps call outside the run."""

    models: WorkflowModels
    tools: WorkflowTools
    knowledge: WorkflowKnowledge
    limits: RunLimits


def run_step(step: Step, deps: StepTools) -> NodeResult:
    """Raises `NodeFailedError`; a missing variable is `variable_missing`."""
    try:
        return RUNNERS[step.kind](step, deps)
    except VariableMissingError as error:
        raise NodeFailedError("variable_missing", f"No value for {{{{{error.reference}}}}}.") from error


def _start(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001 - same signature for every node
    return NodeResult(outputs=step.scope.get(step.key, {}), handle=OUT)


def _template(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    return NodeResult(outputs={"text": fill(str(step.settings.get("text", "")), step.scope)}, handle=OUT)


def _condition(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    results = [
        evaluate_rule(rule["operator"], fill(rule["left"], step.scope), fill(str(rule.get("right", "")), step.scope))
        for rule in step.settings.get("rules", [])
    ]
    passed = all_or_any(str(step.settings.get("match", "all")), results)
    return NodeResult(outputs={"result": passed}, handle=TRUE if passed else FALSE)


def _end(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    outputs = {item["name"]: resolve(item["value"], step.scope) for item in step.settings.get("outputs", [])}
    return NodeResult(outputs=outputs, handle=OUT)


def _llm(step: Step, deps: StepTools) -> NodeResult:
    answer = deps.models.complete(
        step.workspace_id,
        step.settings["model"],
        fill(str(step.settings.get("instructions", "")), step.scope),
        fill(str(step.settings["message"]), step.scope),
    )
    outputs: dict[str, Any] = {"text": answer.text}
    if step.settings.get("json"):
        parsed = _json(answer.text)
        if parsed is None:
            raise NodeFailedError("invalid_json", "The model's answer is not valid JSON.")
        outputs["json"] = parsed
    return NodeResult(outputs, OUT, answer.input_tokens, answer.output_tokens)


def _tool(step: Step, deps: StepTools) -> NodeResult:
    if step.settings.get("mode") == "approval":
        raise NodeFailedError("approval_unavailable", "Tool steps that need approval are not available yet.")
    arguments = {name: resolve(str(value), step.scope) for name, value in step.settings.get("arguments", {}).items()}
    key = f"workflow:{step.run_id}:{step.key}:{step.attempt}"
    text = deps.tools.call(step.workspace_id, step.run_id, str(step.settings["tool"]), arguments, key)
    outputs: dict[str, Any] = {"text": text}
    parsed = _json(text)
    if parsed is not None:
        outputs["json"] = parsed
    return NodeResult(outputs, OUT)


def _knowledge(step: Step, deps: StepTools) -> NodeResult:
    passages = deps.knowledge.search(
        step.workspace_id,
        [str(kb) for kb in step.settings.get("knowledge_base_ids", [])],
        fill(str(step.settings["query"]), step.scope),
        int(step.settings.get("top_k", 5)),
    )
    listed = [{"document": p.document, "text": p.text, "score": p.score} for p in passages]
    return NodeResult({"passages": listed, "text": "\n\n".join(p.text for p in passages)}, OUT)


def _unavailable(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    raise NodeFailedError(f"{step.kind.value}_unavailable", "This kind of step is not available yet.")


def _json(text: str) -> Any:
    stripped = text.strip()
    fenced = FENCE.match(stripped)
    try:
        return json.loads(fenced.group(1) if fenced else stripped)
    except ValueError:
        return None


def items_of(settings: Mapping[str, Any], scope: Scope, limit: int) -> list[Any]:
    """The For-each list. Raises `NodeFailedError` past the item limit, `VariableMissingError` without a value."""
    items = as_list(resolve(str(settings["list"]), scope))
    if len(items) > limit:
        raise NodeFailedError("too_many_items", f"The list has {len(items)} items; at most {limit} may run.")
    return items


def item_scope(scope: Scope, item: Any, index: int) -> dict[str, Any]:
    return {**scope, "item": item, "index": index}


def item_output(result: NodeResult) -> Any:
    """What one item adds to `results`: the step's main output."""
    outputs = result.outputs
    for name in ("json", "answer", "text"):
        if name in outputs:
            return outputs[name]
    return as_text(outputs)


RUNNERS: Mapping[NodeType, Callable[[Step, StepTools], NodeResult]] = {
    NodeType.START: _start,
    NodeType.TEMPLATE: _template,
    NodeType.CONDITION: _condition,
    NodeType.END: _end,
    NodeType.LLM: _llm,
    NodeType.TOOL: _tool,
    NodeType.KNOWLEDGE: _knowledge,
    NodeType.AGENT: _unavailable,
    NodeType.ASK: _unavailable,
}
"""For-each runs in the run service, which stores each item as it ends."""
