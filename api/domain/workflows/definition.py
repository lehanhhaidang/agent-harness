"""Versioned catalog entries shared by workflow node families."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from domain.workflows.collections import OPERATORS as FILTER_OPERATORS
from domain.workflows.collections import FilterSettings
from domain.workflows.service_nodes import Service
from enums.workflows import Effect, NodeType

type Settings = Mapping[str, Any]
type Check = Callable[[Settings], Iterable[str | tuple[str, str]]]
"""A node type's settings check. It yields the setting that is wrong, or `(setting, code)`."""


@dataclass(frozen=True)
class Definition:
    kind: NodeType
    group: str
    outputs: frozenset[str]
    check: Check
    version: int = 1
    mode: str = "once"
    aliases: tuple[str, ...] = ()
    form: str = "custom"
    ports: tuple[str, ...] = ("out",)
    effect: Effect | Callable[[Settings], Effect] = Effect.NONE
    """Fixed, or decided by the settings; read it through `effect_of`."""
    costly: bool = False
    """Running it may spend model tokens or start other work."""
    can_fail: bool = False
    """Has the error branch, and retry unless `can_retry` is off."""
    can_retry: bool = True
    """Off for steps that try again by their own rules or would repeat work already done."""
    summary: tuple[str, ...] = ()
    """Settings the canvas card shows, most important first."""
    collection_fields: tuple[str, ...] = ()

    require_all_inputs: bool = False
    """Skip the node if any declared input is skipped, even when another branch produced data."""
    input_ports: tuple[str, ...] = ("in",)
    container: bool = False
    """Other nodes may name it as their `parent`; it runs them once per item or round."""
    settings_model: type[BaseModel] | None = None

    service: Service | None = None
    """The operations of a step for one outside service; the editor draws its form from them."""

    dynamic_ports: Callable[[Settings], tuple[str, ...]] | None = None

    def active_ports(self, settings: Settings) -> tuple[str, ...]:
        return self.dynamic_ports(settings) if self.dynamic_ports else self.ports

    def effect_of(self, settings: Settings) -> Effect:
        return self.effect(settings) if callable(self.effect) else self.effect

    @property
    def schema(self) -> dict[str, Any]:
        if self.settings_model:
            return self.settings_model.model_json_schema()
        return FilterSettings.model_json_schema() if self.form == "rules" else {"type": "object"}

    @property
    def operators(self) -> dict[str, list[str]]:
        return FILTER_OPERATORS if self.form == "rules" or self.kind is NodeType.SWITCH else {}
