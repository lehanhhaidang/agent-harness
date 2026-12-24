"""Tool plugin credentials (spec P3-02) and custom tools: OpenAPI imports, HTTP tools, and apps (spec P3-04)."""

from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.base import IdMixin, TimestampMixin, TypeBase
from models.types import JSONColumn, LongText, StringUUID

TOOL_PLUGIN_NAME_LENGTH = 64
TOOL_IMPORT_NAME_LENGTH = 100
TOOL_NAME_LENGTH = 64


class ToolCredential(IdMixin, TimestampMixin, TypeBase):
    """Invariant: `encrypted_values` is ciphertext bound to (`workspace_id`, `plugin`); never plaintext."""

    __tablename__ = "tool_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "plugin"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    plugin: Mapped[str] = mapped_column(String(TOOL_PLUGIN_NAME_LENGTH))
    encrypted_values: Mapped[str] = mapped_column(LongText)


class ToolImport(IdMixin, TimestampMixin, TypeBase):
    """An imported OpenAPI document or an HTTP tool (stored as a one-operation document), spec P3-04.

    Invariants: `identifier` is unique in the workspace; `operations` holds only the operations the admin
    kept, already parsed; `encrypted_auth` is ciphertext bound to (`workspace_id`, `id`), never plaintext.
    """

    __tablename__ = "tool_imports"
    __table_args__ = (UniqueConstraint("workspace_id", "identifier"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(TOOL_IMPORT_NAME_LENGTH))
    identifier: Mapped[str] = mapped_column(String(TOOL_NAME_LENGTH))
    document: Mapped[str] = mapped_column(LongText)
    server_url: Mapped[str] = mapped_column(LongText)
    operations: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, default_factory=list)
    http_form: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, nullable=True, default=None)
    encrypted_auth: Mapped[str | None] = mapped_column(LongText, nullable=True, default=None)


class AppTool(IdMixin, TimestampMixin, TypeBase):
    """An app offered as a tool (spec P3-04, items 9-12).

    Invariants: `name` is unique in the workspace; the hidden
    `app_tool` deployment and its one technical end user belong to `app_id` and are deleted with this row.
    """

    __tablename__ = "app_tools"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    app_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    end_user_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("end_users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(TOOL_NAME_LENGTH))
    """The tool name the model calls: `app__<identifier>`."""
    label: Mapped[str] = mapped_column(String(TOOL_IMPORT_NAME_LENGTH))
    """The name the admin gave."""
    description: Mapped[str] = mapped_column(LongText)


class WorkflowTool(IdMixin, TimestampMixin, TypeBase):
    """A workflow offered to agents as a tool (spec W10-02).

    Invariants: a workflow is offered at most once; `name` is unique in the workspace and never changes, because
    agents hold the tool by it.
    """

    __tablename__ = "workflow_tools"
    __table_args__ = (UniqueConstraint("workspace_id", "name"), UniqueConstraint("workflow_id"))

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    workflow_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workflows.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(TOOL_NAME_LENGTH))
    """The tool name the model calls: `workflow__<identifier>`."""
    label: Mapped[str] = mapped_column(String(TOOL_IMPORT_NAME_LENGTH))
    description: Mapped[str] = mapped_column(LongText)


class DeploymentWorkflow(IdMixin, TimestampMixin, TypeBase):
    """A workflow that the keys of an `api` deployment may call (spec W10-09). No row, no access."""

    __tablename__ = "deployment_workflows"
    __table_args__ = (UniqueConstraint("deployment_id", "workflow_tool_id"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    deployment_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("deployments.id", ondelete="CASCADE"))
    workflow_tool_id: Mapped[UUID] = mapped_column(
        StringUUID, ForeignKey("workflow_tools.id", ondelete="CASCADE"), index=True
    )
