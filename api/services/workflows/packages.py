"""Portable v1 workflow drafts. Preview is read-only and confirmation rechecks all bindings."""

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from domain.workflows.chat import is_chat_trigger
from domain.workflows.checks import publish_problems
from domain.workflows.graph import GraphShapeError, dump, parse
from domain.workflows.nodes import REGISTRY
from libs.caller import AdminCaller
from services.workflows.contracts import MAX_DESCRIPTION, MAX_NAME, NewWorkflow, WorkflowId
from services.workflows.service import WorkflowService


class PackageError(ValueError):
    """Safe codes only. Never echo the submitted value."""

    def __init__(self, code: str, path: str = "graph") -> None:
        super().__init__(code)
        self.code = code
        self.path = path


class Slot(BaseModel, extra="forbid"):
    alias: str = Field(pattern=r"^slot_[0-9]+$")
    kind: str
    channel: str = ""


class Package(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    format_version: int
    name: str = Field(min_length=1, max_length=MAX_NAME)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)
    graph: dict[str, Any]
    dependencies: list[Slot]


class Choice(BaseModel):
    id: str
    name: str
    kind: str
    channel: str = ""


class Preview(BaseModel):
    preview_id: str
    dependencies: list[Slot]
    choices: list[Choice]
    warnings: list[str]


class Receipt(BaseModel):
    request_id: UUID
    digest: str


class ImportStore(Protocol):
    """Insert an inactive draft once per workspace and request. Reject conflicting retries."""

    def import_once(self, caller: AdminCaller, new: NewWorkflow, receipt: Receipt) -> WorkflowId: ...


_PRIVATE = re.compile(
    r"^(?:access_token|refresh_token|api_key|apikey|x_api_key|authorization|cookie|set_cookie|password|token|secret|credentials?|webhook_token|form_token|client_secret|private_key|signed_url)$",
    re.IGNORECASE,
)
_RUNTIME = {"pins", "pin", "history", "runs", "cursor_state", "dedup_history", "webhook_token", "form_token", "run_id"}
_SLOTS = {
    "connection_id",
    "credential_id",
    "agent_id",
    "knowledge_base_ids",
    "workflow_id",
    "error_workflow_id",
    "table_id",
    "file_id",
    "tool",
    "chat",
    "resource_id",
    "skill_id",
    "profile_id",
}


def _walk(value: Any, replace: Callable[[str, Any], Any], *, export: bool = False) -> Any:
    if isinstance(value, list):
        return [_walk(v, replace, export=export) for v in value]
    if not isinstance(value, dict):
        return value
    result: dict[str, Any] = {}
    for key, child in value.items():
        if key in _RUNTIME and export:
            continue
        if _PRIVATE.fullmatch(key.replace("-", "_")) or key in _RUNTIME:
            raise PackageError("secret_in_package", "settings")
        if key == "chat" and isinstance(child, dict) and is_chat_trigger(child):
            result[key] = child  # Start's settings for chat messages, not a chat to send to
        elif key in _SLOTS and child and not (key == "chat" and str(child).startswith("{{")):
            kind = "workflow_id" if key == "error_workflow_id" else key
            result[key] = [replace(kind, c) for c in child] if isinstance(child, list) else replace(kind, child)
        else:
            result[key] = _walk(child, replace, export=export)
    return result


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _bind(package: Package, mapping: Mapping[str, str], choices: list[Choice]) -> dict[str, Any]:
    slots = {d.alias: d for d in package.dependencies}
    if len(slots) != len(package.dependencies) or set(mapping) - set(slots):
        raise PackageError("dependency_type_mismatch")
    used = set()

    def replace(kind: str, alias: Any) -> str:
        slot = slots.get(alias) if isinstance(alias, str) else None
        if not slot or slot.kind != kind:
            raise PackageError("dependency_type_mismatch", kind)
        used.add(alias)
        target = mapping.get(alias, "")
        if kind == "chat":
            return target.strip()
        if target and not any((c.id, c.kind, c.channel) == (target, kind, slot.channel) for c in choices):
            raise PackageError("dependency_type_mismatch", kind)
        return target

    graph = _walk(package.graph, replace)
    if set(slots) != used:
        raise PackageError("dependency_type_mismatch")
    return graph


@dataclass(frozen=True)
class WorkflowPackages:
    """Portable single-graph packages. Child workflows remain explicit external slots."""

    workflows: WorkflowService
    store: ImportStore
    options: Callable[[AdminCaller], list[Choice]]
    max_bytes: int

    def export(self, caller: AdminCaller, workflow_id: WorkflowId, version: int | None) -> Package:
        record = self.workflows.get(caller, workflow_id)
        raw = record.draft if version is None else self.workflows.version(caller, workflow_id, version).graph
        graph = dump(parse(raw, self.workflows.limits.max_nodes(caller.workspace_id)))
        choices = self.options(caller)
        slots: dict[tuple[str, str], Slot] = {}

        def replace(kind: str, value: Any) -> str:
            key = (kind, str(value))
            if key not in slots:
                channel = next((c.channel for c in choices if c.kind == kind and c.id == str(value)), "")
                slots[key] = Slot(alias=f"slot_{len(slots) + 1}", kind=kind, channel=channel)
            return slots[key].alias

        graph = _walk(graph, replace, export=True)
        return Package(
            format_version=1,
            name=record.summary.name,
            description=record.summary.description,
            graph=graph,
            dependencies=list(slots.values()),
        )

    def inspect(self, caller: AdminCaller, raw: dict[str, Any], mapping: Mapping[str, str]) -> tuple[Package, Preview]:
        try:
            if len(json.dumps(raw, allow_nan=False).encode()) > self.max_bytes:
                raise PackageError("package_too_large")
            if raw.get("format_version") != 1:
                raise PackageError("unsupported_package_version", "format_version")
            package = Package.model_validate(raw)
            choices = self.options(caller)
            graph = parse(_bind(package, mapping, choices), self.workflows.limits.max_nodes(caller.workspace_id))
            for node in graph.nodes:
                if (node.type, node.version) not in REGISTRY:
                    raise PackageError("node_version_unavailable", node.key)
            warnings = [f"{p.node or 'graph'}.{p.setting or ''} {p.code}" for p in publish_problems(graph)]
            package.graph = dump(graph)
            return package, Preview(
                preview_id=_digest([str(caller.workspace_id), str(caller.account_id), raw]),
                dependencies=package.dependencies,
                choices=choices,
                warnings=warnings,
            )
        except PackageError:
            raise
        except GraphShapeError as error:
            raise PackageError(error.reason) from error
        except (ValueError, TypeError, KeyError, RecursionError, OverflowError) as error:
            raise PackageError("invalid_package") from error

    def confirm(
        self, caller: AdminCaller, raw: dict[str, Any], preview: Receipt, mapping: Mapping[str, str]
    ) -> WorkflowId:
        package, checked = self.inspect(caller, raw, mapping)
        if preview.digest != checked.preview_id:
            raise PackageError("import_preview_stale")
        receipt = Receipt(request_id=preview.request_id, digest=_digest([preview.digest, mapping]))
        suffix = f" ({str(preview.request_id)[:8]})"
        new = NewWorkflow(
            name=package.name[: MAX_NAME - len(suffix)] + suffix,
            description=package.description,
            draft=package.graph,
            created_by=caller.account_id,
        )
        return self.store.import_once(caller, new, receipt)
