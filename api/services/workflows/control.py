"""Control nodes resume from stored UTC deadlines, including after a duplicate queue delivery."""

import json
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any
from uuid import uuid4

from domain.workflows.collections import CollectionContext, CollectionError
from domain.workflows.control import SwitchSettings, WaitSettings
from domain.workflows.values import fill
from enums.workflows import NodeType
from services.workflows.replies import respond
from services.workflows.run_contracts import NodeFailedError, NodeResult, NodeWaitingError
from services.workflows.step_contracts import Step, StepTools


def _switch(step: Step, deps: StepTools) -> NodeResult:
    settings = SwitchSettings.model_validate(step.settings)
    context = CollectionContext(str(step.run_id), deps.limits.max_items, deps.limits.max_body_bytes)
    ports: dict[str, dict[str, Any]] = {}
    try:
        rows = settings.source.resolve(step.scope)
        if not isinstance(rows, list):
            raise NodeFailedError("collection_expected")
        if len(rows) > context.item_limit:
            raise NodeFailedError("item_limit_exceeded")
        context.check(rows)
        for index, raw in enumerate(rows):
            item = _item(settings, step, index, raw)
            selected = []
            for rule in settings.rules:
                if rule.evaluate(item["json"], index):
                    selected.append(rule.handle)
                    if not settings.all_matches:
                        break
            for handle in selected or ["fallback"]:
                ports.setdefault(handle, {"items": []})["items"].append(item)
        context.check(ports)
    except CollectionError as exc:
        raise NodeFailedError(exc.code, str(exc)) from exc
    handle = next(iter(ports), "")
    return NodeResult(ports.get(handle, {"items": []}), handle, ports=ports)


def _item(settings: SwitchSettings, step: Step, index: int, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise NodeFailedError("item_type_mismatch")
    if step.linked:
        if (
            not isinstance(raw.get("json"), dict)
            or not isinstance(raw.get("sources"), list)
            or not isinstance(raw.get("id"), str)
        ):
            raise NodeFailedError("item_type_mismatch")
        return raw
    source = settings.source.model_dump()
    identity = json.dumps([str(step.run_id), source, index], separators=(",", ":"))
    origin = {**source, "run": str(step.run_id), "index": index, "item_id": identity}
    return {"json": raw, "id": identity, "sources": [origin]}


def _wait(step: Step, deps: StepTools) -> NodeResult:
    settings = WaitSettings.model_validate(step.settings)
    now = deps.clock()
    if stored := step.earlier.get("resume_at"):
        due = datetime.fromisoformat(stored)
    else:
        try:
            due = settings.until or now + timedelta(seconds=settings.seconds or 0)
        except OverflowError as exc:
            raise NodeFailedError("invalid_deadline") from exc
    if due > now:
        if deps.later is None:
            raise NodeFailedError("scheduler_unavailable")
        callback = partial(deps.later, step.run_id, (due - now).total_seconds())
        raise NodeWaitingError(uuid4(), {"resume_at": due.astimezone(UTC).isoformat()}, then=callback)
    return NodeResult({"resumed_at": now.isoformat()}, "out")


def _stop(step: Step, _deps: StepTools) -> NodeResult:
    raise NodeFailedError(step.settings["code"], fill(step.settings["message"], step.scope))


def _pass(step: Step, _deps: StepTools) -> NodeResult:
    data = step.ports.get("in", {})
    return NodeResult(dict(data), "out")


CONTROL_RUNNERS = {
    (NodeType.SWITCH, 1): _switch,
    (NodeType.WAIT, 1): _wait,
    (NodeType.NO_OP, 1): _pass,
    (NodeType.STOP_ERROR, 1): _stop,
    (NodeType.RESPOND_TO_WEBHOOK, 1): respond,
}
