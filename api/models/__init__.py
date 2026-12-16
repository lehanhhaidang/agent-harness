"""SQLAlchemy table mappings only.

Importing this package registers every table on `TypeBase.metadata`, which
Alembic uses for autogeneration.
"""

from models.accounts import Account, SetupState, Workspace, WorkspaceMember
from models.approvals import ApprovalRequest, RunState, ToolExecution
from models.apps import (
    App,
    AppRole,
    Deployment,
    DeploymentApiKey,
    DeploymentApiKeyRole,
    DeploymentRoleMapping,
    DeploymentSigningKey,
    PromptVersion,
)
from models.audit import AuditEvent
from models.base import TypeBase
from models.chat import Conversation, Message, MessageAttachment
from models.embeddings import EmbeddingCacheEntry, EmbeddingUsage
from models.end_users import EndUser
from models.knowledge import (
    AppKnowledgeBase,
    AppRetrievalSettings,
    Document,
    DocumentRole,
    ExternalKnowledgeApi,
    KnowledgeBase,
    KnowledgeBaseRole,
    Segment,
    UploadedFile,
    WorkspaceUploadLimits,
)
from models.mcp import McpServer, McpTool
from models.providers import ProviderCredential
from models.sandbox import CodeSandboxSetting
from models.tool_policy import AppToolAttachment, AppToolRoleMode
from models.tools import AppTool, ToolCredential, ToolImport
from models.workflows import Workflow, WorkflowNodeRun, WorkflowRequest, WorkflowRun, WorkflowVersion

__all__ = [
    "Account",
    "App",
    "AppKnowledgeBase",
    "AppRetrievalSettings",
    "AppRole",
    "AppTool",
    "AppToolAttachment",
    "AppToolRoleMode",
    "ApprovalRequest",
    "AuditEvent",
    "CodeSandboxSetting",
    "Conversation",
    "Deployment",
    "DeploymentApiKey",
    "DeploymentApiKeyRole",
    "DeploymentRoleMapping",
    "DeploymentSigningKey",
    "Document",
    "DocumentRole",
    "EmbeddingCacheEntry",
    "EmbeddingUsage",
    "EndUser",
    "ExternalKnowledgeApi",
    "KnowledgeBase",
    "KnowledgeBaseRole",
    "McpServer",
    "McpTool",
    "Message",
    "MessageAttachment",
    "PromptVersion",
    "ProviderCredential",
    "RunState",
    "Segment",
    "SetupState",
    "ToolCredential",
    "ToolExecution",
    "ToolImport",
    "TypeBase",
    "UploadedFile",
    "Workflow",
    "WorkflowNodeRun",
    "WorkflowRequest",
    "WorkflowRun",
    "WorkflowVersion",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceUploadLimits",
]
