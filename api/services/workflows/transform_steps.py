"""Run data transforms. Only declared collection fields may carry existing lineage."""

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from domain.workflows.collections import Binding, CollectionContext, CollectionError, Path
from domain.workflows.joins import compare, merge
from domain.workflows.marks import Mark
from domain.workflows.nodes import REGISTRY
from domain.workflows.rows import Output, Rows, inputs, value
from domain.workflows.structured import checked_json
from domain.workflows.transform_nodes import (
    TRANSFORM_NODES,
    Aggregate,
    Code,
    Compare,
    Dedupe,
    Edit,
    Limit,
    Merge,
    Pair,
    Project,
    Single,
    Sort,
    Summary,
)
from domain.workflows.transforms import dedupe, edit, keep_newer, project, sort, summarize
from services.workflows.resources import WorkflowResources
from services.workflows.run_contracts import NodeFailedError, NodeResult
from services.workflows.step_contracts import Step, StepTools


def source_rows(step: Step, binding: Binding, ctx: CollectionContext, scope: Mapping[str, Any] | None = None) -> Rows:
    source = step.graph.by_key.get(binding.node_key) if step.graph else None
    linked = step.linked
    if source:
        linked = len(binding.path) == 1 and binding.path[0] in REGISTRY[source.type, source.version].collection_fields
    return inputs(binding.resolve(step.scope if scope is None else scope), binding, ctx, linked)


def _port(step: Step, port: str, path: Path, context: CollectionContext) -> Rows:
    if port not in step.ports:
        return []
    edge = next((e for e in step.graph.incoming(step.node_key) if e.target_port == port), None) if step.graph else None
    binding = Binding(node_key=edge.source if edge else port, port=edge.handle if edge else "out", path=path)
    return source_rows(step, binding, context, {binding.node_key: step.ports[port]})


def _join(step: Step, config: Pair, out: Output) -> NodeResult:
    left = _port(step, "a", config.a_path, out.context)
    right = _port(step, "b", config.b_path, out.context)
    received = len(left) + len(right)
    ports = {}
    extra: dict[str, Any] = {}
    if isinstance(config, Compare):
        groups = compare(config, left, right, out)
        extra.update(groups)
        ports = {key: {"items": rows, "count": len(rows), "received": received} for key, rows in groups.items()}
    elif isinstance(config, Merge):
        extra.update(merge(config, left, right, out))
    data = {"items": out.rows, "received": received, "count": len(out.rows), **extra}
    out.context.check([data, ports])
    return NodeResult(data, "out", ports=ports)


def _code(step: Step, deps: StepTools, config: Code, rows: Rows, out: Output) -> None:
    if not rows:
        return
    batches = [[row] for row in rows] if config.mode == "item" else [rows]
    for i, group in enumerate(batches):
        data = [row["json"] for row in group]
        # Only JSON-derived Python literals are inserted. No code runs in this process.
        source = f"data = {ascii(data[0] if config.mode == 'item' else data)}\n{config.code}"
        key = f"workflow:{step.run_id}:{step.key}:{step.attempt}:{i}"
        try:
            result = deps.tools.call(step.workspace_id, step.run_id, "run_code", {"code": source}, key)
        except NodeFailedError as error:
            if error.code in {"tool_not_found", "tool_unavailable"}:
                raise NodeFailedError("sandbox_unavailable") from error
            raise
        try:
            parsed = checked_json(result.removeprefix("stdout:\n").removeprefix("result:\n"), config.output_schema)
        except CollectionError as error:
            raise NodeFailedError("output_type_mismatch", f"Item {i + 1}: {error}") from error
        out.emit(parsed, group)


def _single(step: Step, deps: StepTools, config: Single, rows: Rows, out: Output) -> dict[str, Any]:
    def store() -> WorkflowResources:
        if not deps.resources:
            raise NodeFailedError("resources_unavailable")
        return deps.resources

    def claim(key: str) -> bool:
        return store().claim(step.workspace_id, step.run_id, step.node_key, key)

    def newer(marks: list[Mark]) -> list[bool]:
        assert isinstance(config, Dedupe)
        return store().newer(step.workspace_id, step.run_id, step.node_key, config.mode, marks)

    if isinstance(config, Dedupe):
        if config.by_mark:
            return {"discarded": keep_newer(config, rows, out, newer)}
        return {"discarded": dedupe(config, rows, out, claim)}
    if isinstance(config, Code):
        _code(step, deps, config, rows, out)
    else:
        _pure(step, config, rows, out)
    return {}


def _pure(step: Step, config: Single, rows: Rows, out: Output) -> None:
    if isinstance(config, Limit):
        out.rows = rows[-config.limit :] if config.last and config.limit else rows[: config.limit]
    elif isinstance(config, Sort):
        out.rows = sort(config, rows)
    elif isinstance(config, Edit):
        edit(config, rows, out)
    elif isinstance(config, Aggregate):
        out.emit({config.target: [value(row, config.path, i) for i, row in enumerate(rows)]}, rows)
    elif isinstance(config, Summary):
        summarize(config, rows, out)
    elif isinstance(config, Project):
        project(step.kind, config, rows, out)


def transform(step: Step, deps: StepTools) -> NodeResult:
    ctx = CollectionContext(str(step.run_id), deps.limits.max_items, deps.limits.max_body_bytes)
    out = Output(ctx, step.node_key)
    model = REGISTRY[step.kind, step.version].settings_model
    assert model is not None
    try:
        config = model.model_validate(step.settings)
        if isinstance(config, Pair):
            return _join(step, config, out)
        assert isinstance(config, Single)
        rows = source_rows(step, config.source, ctx)
        extra = _single(step, deps, config, rows, out)
        outputs = {"items": out.rows, "count": len(out.rows), "received": len(rows), **extra}
        ctx.check(outputs)
        return NodeResult(outputs, "out")
    except ValidationError as error:
        key = error.errors()[0]["loc"]
        raise NodeFailedError("invalid_limit" if key == ("limit",) else "setting_invalid") from error
    except CollectionError as error:
        raise NodeFailedError(error.code, str(error)) from error
    except (ValueError, OverflowError, RecursionError) as error:
        raise NodeFailedError("invalid_value") from error


TRANSFORM_RUNNERS = {(definition.kind, definition.version): transform for definition in TRANSFORM_NODES}
