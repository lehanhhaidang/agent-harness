"""MCP servers and their reviewed tools (spec P3-03)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from enums.mcp import McpAuthKind, McpGrant, McpServerStatus, McpToolStatus
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import HASH_LENGTH
from models.types import EnumText, JSONColumn, LongText, StringUUID

SERVER_NAME_LENGTH = 100
IDENTIFIER_LENGTH = 24
TOOL_NAME_LENGTH = 255


class McpServer(IdMixin, TimestampMixin, TypeBase):
    """Invariants: `identifier` and `url_hash` are unique in the workspace; `encrypted_connection` (URL, headers,
    OAuth client and tokens) is ciphertext bound to (`workspace_id`, `id`), never plaintext."""

    __tablename__ = "mcp_servers"
    __table_args__ = (UniqueConstraint("workspace_id", "identifier"), UniqueConstraint("workspace_id", "url_hash"))

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(SERVER_NAME_LENGTH))
    identifier: Mapped[str] = mapped_column(String(IDENTIFIER_LENGTH))
    url_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    encrypted_connection: Mapped[str] = mapped_column(LongText)
    auth: Mapped[McpAuthKind] = mapped_column(EnumText(McpAuthKind))
    grant: Mapped[McpGrant] = mapped_column(EnumText(McpGrant))
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    status: Mapped[McpServerStatus] = mapped_column(EnumText(McpServerStatus))
    failed_runs: Mapped[int] = mapped_column(Integer, default=0)
    """Runs in a row that could not use the server."""


class McpTool(IdMixin, TimestampMixin, TypeBase):
    """One tool of a server as last listed, next to the definition an admin approved.

    Invariant: a tool is offered to a run only while `status` is `approved` and the server's current
    definition hashes to `approved_hash`.
    """

    __tablename__ = "mcp_tools"
    __table_args__ = (UniqueConstraint("server_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    server_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("mcp_servers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(TOOL_NAME_LENGTH))
    definition: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    definition_hash: Mapped[str] = mapped_column(String(HASH_LENGTH))
    status: Mapped[McpToolStatus] = mapped_column(EnumText(McpToolStatus))
    approved_definition: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True, default=None)
    approved_hash: Mapped[str | None] = mapped_column(String(HASH_LENGTH), default=None)
    approved_by: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("accounts.id", ondelete="SET NULL"), default=None
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
