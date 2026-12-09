"""One namespace for the prefixes of workspace-defined tools (specs P3-03 and P3-04).

MCP servers and OpenAPI imports both name tools `<identifier>__<tool>`, but live in two tables, so no unique
constraint covers both. Callers take the workspace row's lock here before inserting, which makes the check and
the insert one step for that workspace.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from libs.caller import WorkspaceId
from models import McpServer, ToolImport, Workspace
from services.tools.custom_contracts import ToolNameTakenError


def claim_identifier(
    session: Session, workspace_id: WorkspaceId, identifier: str, *, other_than: object = None
) -> None:
    """Raises `ToolNameTakenError` when an MCP server or import other than `other_than` uses `identifier`.

    The workspace row stays locked until the caller's transaction ends.
    """
    session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    for table in (McpServer, ToolImport):
        statement = select(table.id).where(table.workspace_id == workspace_id, table.identifier == identifier)
        if any(found != other_than for found in session.scalars(statement)):
            raise ToolNameTakenError
