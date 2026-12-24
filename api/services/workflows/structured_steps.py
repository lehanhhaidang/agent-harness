"""Validated model and agent outputs. A paused agent resumes its current item, preserving completed calls."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace

from pydantic import ValidationError

from domain.workflows.collections import CollectionContext, CollectionError
from domain.workflows.rows import Output, Rows
from domain.workflows.structured import OutputSettings, checked_json, correlate, index_keys
from domain.workflows.values import fill
from enums.workflows import NodeType
from services.workflows.run_contracts import NodeFailedError, NodeResult, NodeWaitingError
from services.workflows.step_contracts import Step, StepTools
from services.workflows.transform_steps import source_rows

type Runner = Callable[[Step, StepTools], NodeResult]


@dataclass
class Calls:
    output: Output
    config: OutputSettings
    input_tokens: int
    output_tokens: int

    def record(self, result: NodeResult, batch: Rows, step: Step) -> None:
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        text = result.outputs["answer" if step.kind == NodeType.AGENT else "text"]
        try:
            parsed = checked_json(text, self.config.output_schema)
            spans = correlate(self.config, batch, parsed)
        except CollectionError as error:
            usage = f"Tokens in/out {self.input_tokens}/{self.output_tokens}."
            raise NodeFailedError(error.code, f"Call {len(self.output.rows) + 1}: {error}. {usage}") from error
        data = {
            "structured": parsed,
            "schema_version": step.version,
            "model": step.settings.get("model"),
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        }
        if "chat_run_id" in result.outputs:
            data["chat_run_id"] = result.outputs["chat_run_id"]
        item = self.output.emit(data, batch)
        if spans:
            item["correlation"] = {"path": ["structured", self.config.rows], "spans": spans}

    def wait(self, error: NodeWaitingError) -> NodeWaitingError:
        state = {
            **error.outputs,
            "completed": self.output.rows,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }
        self.output.context.check(state)
        return NodeWaitingError(error.waiting_on, state, error.then)

    def finish(self) -> NodeResult:
        rows = self.output.rows
        structured = [row["json"]["structured"] for row in rows]
        data = {"items": rows, "structured": structured if self.config.mode == "item" else next(iter(structured), None)}
        self.output.context.check(data)
        return NodeResult(data, "out", self.input_tokens, self.output_tokens)


def _prompt(step: Step, config: OutputSettings, batch: Rows) -> Step:
    message = fill(step.settings["message"], step.scope)
    settings = dict(step.settings)
    if config.source:
        payload = [row["json"] for row in batch]
        data = payload[0] if config.mode == "item" else payload
        message += "\nInput data (JSON): " + json.dumps(data, ensure_ascii=False)
    if config.choices:
        match = next((c for c in config.choices if c.rule.evaluate(batch[0]["json"], 0)), None)
        if match:
            settings["model"] = match.model_dump(exclude={"rule"})
        elif not config.fallback:
            raise NodeFailedError("model_not_selected")
    message += "\nReturn only a JSON object matching this schema: " + json.dumps(
        config.output_schema, ensure_ascii=False
    )
    return replace(step, settings={**settings, "message": message, "json": False})


def _execute(step: Step, deps: StepTools, runner: Runner, calls: Calls) -> NodeResult:
    config = calls.config
    batches: list[Rows] = [[]]
    if config.source:
        rows = source_rows(step, config.source, calls.output.context)
        if config.mode == "item" and len(rows) > deps.limits.max_items:
            raise NodeFailedError("item_limit_exceeded")  # every row is a paid call
        batches = [[row] for row in rows] if config.mode == "item" else ([rows] if rows else [])
    first = len(calls.output.rows)
    for number, batch in enumerate(batches[first:], first):
        if config.correlation:
            index_keys([row["json"] for row in batch], config.correlation)
        request = replace(_prompt(step, config, batch), call=number)
        calls.output.context.check(request.settings["message"])
        try:
            result = runner(request, deps)
        except NodeWaitingError as error:
            raise calls.wait(error) from error
        calls.record(result, batch, request)
        step = replace(step, earlier={})
    return calls.finish()


def structured(step: Step, deps: StepTools, runner: Runner) -> NodeResult:
    context = CollectionContext(str(step.run_id), deps.limits.max_body_bytes)
    try:
        config = OutputSettings.model_validate(step.settings["structured"])
        if config.strategy == "native":
            # WorkflowModels and WorkflowAgents expose text completion only.
            raise NodeFailedError("model_capability_missing")
        output = Output(context, step.node_key)
        for row in step.earlier.get("completed", []):
            output.append(row)
        calls = Calls(output, config, step.earlier.get("input_tokens", 0), step.earlier.get("output_tokens", 0))
        return _execute(step, deps, runner, calls)
    except ValidationError as error:
        raise NodeFailedError("unsupported_schema") from error
    except CollectionError as error:
        raise NodeFailedError(error.code, str(error)) from error
