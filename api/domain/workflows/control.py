"""Typed control settings. Switch emits only populated handles."""

from collections.abc import Iterable
from functools import partial
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, ValidationError, model_validator

from domain.workflows.collections import Binding, Rule, StrictRecord
from domain.workflows.definition import Definition, Settings
from domain.workflows.replies import Respond
from enums.workflows import Effect, NodeType


class BranchRule(Rule):
    handle: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,31}$")


class SwitchSettings(StrictRecord):
    source: Binding
    rules: list[BranchRule] = Field(min_length=1)
    all_matches: bool = False

    @model_validator(mode="after")
    def distinct(self) -> "SwitchSettings":
        if len({r.handle for r in self.rules} | {"fallback"}) != len(self.rules) + 1:
            raise ValueError("duplicate_handle")
        return self


class WaitSettings(BaseModel, extra="forbid"):
    seconds: int | None = Field(default=None, ge=0, strict=True)
    until: AwareDatetime | None = None

    @model_validator(mode="after")
    def one_deadline(self) -> "WaitSettings":
        if (self.seconds is None) == (self.until is None):
            raise ValueError("one_deadline_required")
        return self


class ChildSettings(BaseModel, extra="forbid"):
    workflow_id: UUID
    version: int = Field(ge=1, strict=True)
    inputs: dict[str, Any] = Field(default_factory=dict)
    on_error: str = "stop"


class StopSettings(StrictRecord):
    code: str = Field(pattern=r"^[a-zA-Z][a-zA-Z_0-9]{0,63}$")
    message: str = Field(min_length=1)


class PassSettings(StrictRecord):
    """No configuration needed."""


def _check(model: type[BaseModel], settings: Settings) -> Iterable[str]:
    try:
        model.model_validate(settings)
    except ValidationError as exc:
        for error in exc.errors():
            yield str(next(iter(error["loc"]), "settings"))


def _definition(kind: NodeType, model: type[BaseModel], *outputs: str, **options: Any) -> Definition:
    return Definition(kind, "flow", frozenset(outputs), partial(_check, model), settings_model=model, **options)


def _switch_ports(settings: Settings) -> tuple[str, ...]:
    rules = settings.get("rules")
    if not isinstance(rules, list):
        return ("fallback",)
    return (
        *(rule["handle"] for rule in rules if isinstance(rule, dict) and isinstance(rule.get("handle"), str)),
        "fallback",
    )


CONTROL_NODES = (
    _definition(
        NodeType.SWITCH,
        SwitchSettings,
        "items",
        ports=("fallback",),
        dynamic_ports=_switch_ports,
        mode="collection",
        collection_fields=("items",),
        summary=("rules",),
    ),
    _definition(NodeType.WAIT, WaitSettings, "resumed_at", summary=("seconds", "until")),
    _definition(
        NodeType.EXECUTE_WORKFLOW,
        ChildSettings,
        "run_id",
        "outputs",
        effect=Effect.WRITE,
        costly=True,
        can_fail=True,
        can_retry=False,
        summary=("workflow_id",),
    ),
    _definition(NodeType.STOP_ERROR, StopSettings, ports=(), summary=("code", "message")),
    _definition(NodeType.RESPOND_TO_WEBHOOK, Respond, "status", "body", summary=("respond_with", "status")),
    _definition(NodeType.NO_OP, PassSettings, "items", "data"),
)
