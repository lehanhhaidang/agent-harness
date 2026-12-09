"""Comparing a server's tool list with what admins approved (spec P3-03, items 2, 3, and 5). Pure functions."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from domain.tools.mcp_pinning import definition_hash
from enums.mcp import McpToolStatus
from libs.caller import AccountId
from services.mcp.contracts import McpApproval, McpToolChangedError, McpToolRecord


def after_listing(
    current: Sequence[McpToolRecord], definitions: Sequence[Mapping[str, Any]]
) -> tuple[McpToolRecord, ...]:
    """The tools after a `tools/list`.

    An approved tool whose hash differs becomes `changed` and stays so, whatever the server sends later,
    until an admin approves it. A tool that disappeared becomes `removed`; if it returns with exactly the
    approved definition it is approved again.
    """
    known = {tool.name: tool for tool in current}
    listed = {str(d["name"]): d for d in definitions}
    kept = [_relisted(known[name], d) if name in known else _new(d) for name, d in listed.items()]
    gone = [replace(t, status=McpToolStatus.REMOVED) for t in current if t.name not in listed]
    return (*kept, *gone)


def after_approval(
    current: Sequence[McpToolRecord], approvals: Sequence[McpApproval], approved_by: AccountId, now: datetime
) -> tuple[McpToolRecord, ...]:
    """The approved tools pinned to the definitions the admin saw, every other listed tool disabled.

    Raises `McpToolChangedError` when a definition is no longer the one that was shown.
    """
    wanted = {a.name: a.definition_hash for a in approvals}
    available = {t.name: t.definition_hash for t in current if t.status is not McpToolStatus.REMOVED}
    if any(available.get(name) != seen for name, seen in wanted.items()):
        raise McpToolChangedError
    return tuple(_decided(tool, tool.name in wanted, approved_by, now) for tool in current)


def _new(definition: Mapping[str, Any]) -> McpToolRecord:
    return McpToolRecord(
        name=str(definition["name"]),
        definition=definition,
        definition_hash=definition_hash(definition),
        status=McpToolStatus.PENDING,
    )


def _relisted(tool: McpToolRecord, definition: Mapping[str, Any]) -> McpToolRecord:
    current_hash = definition_hash(definition)
    status = tool.status
    if status in (McpToolStatus.APPROVED, McpToolStatus.REMOVED):
        if tool.approved_hash is None:
            status = McpToolStatus.PENDING
        else:
            status = McpToolStatus.APPROVED if current_hash == tool.approved_hash else McpToolStatus.CHANGED
    return replace(tool, definition=definition, definition_hash=current_hash, status=status)


def _decided(tool: McpToolRecord, approved: bool, approved_by: AccountId, now: datetime) -> McpToolRecord:
    if tool.status is McpToolStatus.REMOVED:
        return tool
    if not approved:
        return replace(
            tool,
            status=McpToolStatus.DISABLED,
            approved_definition=None,
            approved_hash=None,
            approved_by=None,
            approved_at=None,
        )
    return replace(
        tool,
        status=McpToolStatus.APPROVED,
        approved_definition=tool.definition,
        approved_hash=tool.definition_hash,
        approved_by=approved_by,
        approved_at=now,
    )
