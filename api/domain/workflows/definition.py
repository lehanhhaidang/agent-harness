"""Versioned catalog entries shared by workflow node families."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from domain.workflows.collections import OPERATORS as FILTER_OPERATORS
from domain.workflows.collections import FilterSettings
from enums.workflows import NodeType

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
    effect: bool = False
    collection_fields: tuple[str, ...] = ()

    require_all_inputs: bool = False
    """Skip the node if any declared input is skipped, even when another branch produced data."""
    input_ports: tuple[str, ...] = ("in",)
    settings_model: type[BaseModel] | None = None

    dynamic_ports: Callable[[Settings], tuple[str, ...]] | None = None

    def active_ports(self, settings: Settings) -> tuple[str, ...]:
        return self.dynamic_ports(settings) if self.dynamic_ports else self.ports

    @property
    def schema(self) -> dict[str, Any]:
        if self.settings_model:
            return self.settings_model.model_json_schema()
        return FilterSettings.model_json_schema() if self.form == "rules" else {"type": "object"}

    @property
    def operators(self) -> dict[str, list[str]]:
        return FILTER_OPERATORS if self.form == "rules" or self.kind is NodeType.SWITCH else {}
