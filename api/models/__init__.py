"""SQLAlchemy table mappings only.

Importing this package registers every table on `TypeBase.metadata`, which
Alembic uses for autogeneration.
"""

from models.accounts import Account, SetupState, Workspace, WorkspaceMember
from models.approvals import ApprovalRequest, RunState, ToolExecution
from models.apps import (
    App,
    Deployment,
    DeploymentApiKey,
    DeploymentSigningKey,
    PromptVersion,
)
from models.audit import AuditEvent
from models.base import TypeBase
from models.channels import ChannelConnection, ChannelSeenChat
from models.chat import Conversation, ConversationSummary, Message, MessageAttachment
from models.embeddings import EmbeddingCacheEntry, EmbeddingUsage
from models.end_users import EndUser
from models.evaluation import EvaluationAnswer, EvaluationDataset, EvaluationDatasetRow, EvaluationRun
from models.http_credentials import HttpCredential
from models.knowledge import (
    AppKnowledgeBase,
    AppRetrievalSettings,
    Document,
    DocumentGraph,
    ExternalKnowledgeApi,
    KnowledgeBase,
    KnowledgeGraph,
    Segment,
    UploadedFile,
    WorkspaceUploadLimits,
)
from models.managed_models import SystemCredential, WorkspaceManagedModel, WorkspaceModelUsage, WorkspaceQuota
from models.mcp import McpServer, McpTool
from models.providers import CustomProvider, ModelContextWindow, ProviderCredential, WorkspaceDefaultEmbedding
from models.sandbox import CodeSandboxSetting
from models.system import SystemSetting
from models.tool_policy import AppToolAttachment
from models.tools import AppTool, DeploymentWorkflow, ToolCredential, ToolImport, WorkflowTool
from models.workflow_resources import WorkflowClaim, WorkflowFile, WorkflowMark, WorkflowTable, WorkflowTableRow
from models.workflows import Workflow, WorkflowNodeRun, WorkflowRequest, WorkflowRun, WorkflowVersion

__all__ = [
    "SystemCredential",
    "WorkspaceManagedModel",
    "WorkspaceModelUsage",
    "WorkspaceQuota",
    "SystemSetting",
    "Account",
    "App",
    "ChannelConnection",
    "ChannelSeenChat",
    "AppKnowledgeBase",
    "AppRetrievalSettings",
    "AppTool",
    "AppToolAttachment",
    "ApprovalRequest",
    "AuditEvent",
    "CodeSandboxSetting",
    "Conversation",
    "ConversationSummary",
    "CustomProvider",
    "DeploymentWorkflow",
    "Deployment",
    "DeploymentApiKey",
    "DeploymentSigningKey",
    "EvaluationAnswer",
    "EvaluationDataset",
    "EvaluationDatasetRow",
    "EvaluationRun",
    "Document",
    "DocumentGraph",
    "EmbeddingCacheEntry",
    "EmbeddingUsage",
    "EndUser",
    "ExternalKnowledgeApi",
    "HttpCredential",
    "KnowledgeBase",
    "KnowledgeGraph",
    "McpServer",
    "McpTool",
    "Message",
    "MessageAttachment",
    "ModelContextWindow",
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
    "WorkflowClaim",
    "WorkflowMark",
    "WorkflowFile",
    "WorkflowTable",
    "WorkflowTableRow",
    "WorkflowNodeRun",
    "WorkflowRequest",
    "WorkflowRun",
    "WorkflowTool",
    "WorkflowVersion",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceDefaultEmbedding",
    "WorkspaceUploadLimits",
]
