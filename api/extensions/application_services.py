"""Composition root.

The only place that reads settings, chooses adapter implementations, and
constructs application services. Transport handlers and Celery tasks receive the
built container; nothing else constructs services or adapters.
"""

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID

from pydantic import SecretStr
from redis import Redis
from redis.asyncio import Redis as AsyncRedis
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner, ToolLimits
from adapters.agent_runtime.summarizer import PydanticAISummarizer
from adapters.agent_runtime.tokens import estimate_tokens
from adapters.auth.host_tokens import CompositeHostTokenVerifier
from adapters.auth.passwords import Argon2PasswordHasher
from adapters.auth.redis_stores import RedisLoginLimiter, RedisRefreshTokenStore
from adapters.auth.signing_keys import PyJwkSigningKeyValidator
from adapters.auth.tokens import CsrfTokens, JwtAccessTokenCodec
from adapters.auth.widget_tokens import JwtWidgetTokenCodec
from adapters.channels.celery_queue import CeleryChannelQueue
from adapters.channels.redis_state import RedisChannelState
from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from adapters.embeddings.redis_query_cache import RedisQueryEmbeddingCache
from adapters.evaluation.question_writer import PydanticAIQuestionWriter
from adapters.evaluation.ragas.orchestration import RetryPolicy
from adapters.evaluation.ragas.scorer import RagasScorer
from adapters.external_knowledge.http_gateway import HttpExternalGateway
from adapters.ingestion.redis_progress import RedisIndexingCancelStore, RedisIndexingProgressStore, RedisLostWorkerStore
from adapters.knowledge_graph.lightrag_engine import DatabaseAddress, LightRagEngine
from adapters.knowledge_graph.passage_reader import ChatPassageReader
from adapters.locks.redis_document_lock import RedisDocumentLock
from adapters.locks.redis_evaluation_lock import RedisEvaluationLock
from adapters.locks.redis_generation_lock import RedisGenerationLock
from adapters.locks.redis_graph_lock import RedisGraphLock
from adapters.locks.redis_run_lock import RedisRunLock
from adapters.mcp.addresses import McpAddressChecker
from adapters.mcp.connector import SdkMcpConnector
from adapters.mcp.oauth import HttpMcpOAuthGateway
from adapters.mcp.redis_stores import RedisSignInStore, RedisTokenLock
from adapters.openapi.outbound import GuardedAddressChecker, GuardedDocumentFetcher
from adapters.openapi.reader import SpecValidatorReader
from adapters.provider_credentials import (
    ProviderEmbeddingCredentials,
    ProviderJudgeCredentials,
    ProviderServiceCredentials,
)
from adapters.queue.celery_evaluation_queue import CeleryEvaluationQueue
from adapters.queue.celery_generation_queue import CeleryGenerationQueue
from adapters.queue.celery_graph_queue import CeleryGraphQueue
from adapters.queue.celery_index_queue import CeleryIndexQueue
from adapters.queue.celery_run_queue import CeleryRunQueue
from adapters.queue.celery_workflow_queue import CeleryWorkflowQueue
from adapters.rate_limits.redis_sliding_window import RedisSlidingWindowLimiter
from adapters.readers.builtin import BuiltinReader
from adapters.readers.catalog import OptionalReaders, build_reader_registry
from adapters.redis_keys import WORKFLOW_RUN_LOCK_PREFIX
from adapters.setup_agent.bundle import bundle_source
from adapters.setup_agent.models import ProviderModelOptions
from adapters.storage.local_file_store import LocalFileStore
from adapters.streams.run_events import AsyncRedisRunEventWaiter, RedisRunEventStream, RedisStopFlags
from adapters.workflows.client_tokens import ClientTokens, RedisTokenStore
from adapters.workflows.event_source import HttpEventSource
from adapters.workflows.limits import CeilingWorkflowLimits
from adapters.workflows.listener_states import RedisListenerStates
from adapters.workflows.notify import LateRunEnd, WorkflowNotifyingRunStore
from adapters.workflows.reply_signal import AsyncRedisReplySignal, RedisReplyBell
from adapters.workflows.resource_http import GuardedResourceHttp
from adapters.workflows.schedules import CroniterSchedules
from adapters.workflows.sign_in_store import RedisHttpSignInStore, RedisRenewalLock
from adapters.workflows.spreadsheets import Spreadsheets
from adapters.workflows.steps import (
    ChatWorkflowModels,
    ConnectionWorkflowChannels,
    RetrievalWorkflowKnowledge,
    ServiceWorkflowTools,
)
from configs import HarnessSettings
from extensions.database import build_engine, build_session_factory
from extensions.outbound import build_outbound_policy, build_resolver
from extensions.redis_setup import build_async_redis, build_redis
from extensions.secret_key import resolve_secret_key
from libs.caller import AdminCaller, WorkspaceId
from libs.clock import utcnow
from libs.ids import new_id
from libs.keys import derive_key
from libs.outbound_http import GuardedOutboundHttp
from providers.registry import (
    ToolPorts,
    build_channel_catalog,
    build_embedding_registry,
    build_plugin_catalog,
    build_rerank_registry,
    build_sandbox_catalog,
    build_tool_catalog,
)
from providers.sandbox.monty import MontySandbox
from providers.tool.admin import ADMIN_TOOL_NAMES, PROVIDER_KEY_HANDLER
from providers.tool.openapi_caller import OpenApiOperationCaller
from repositories.accounts.account_repository import SqlAccountStore
from repositories.accounts.setup_repository import SqlSetupStore
from repositories.admin_tools.admin_repository import SqlAdminTools
from repositories.api_keys.api_key_repository import SqlApiKeyStore
from repositories.approvals.approval_repository import SqlApprovalStore
from repositories.apps.app_repository import SqlAppStore
from repositories.apps.deletion_repository import SqlAppDeletionStore
from repositories.apps.prompt_repository import SqlPromptStore
from repositories.audit.audit_repository import SqlAuditLog
from repositories.channels.connection_repository import (
    SqlChannelDeploymentStore,
    SqlChannelSeenChatStore,
    SqlConnectionStore,
    SqlConnectionUsages,
)
from repositories.chat.chat_repository import SqlChatConfigSource, SqlChatStore, SqlUsageStore
from repositories.chat.conversation_log_repository import SqlConversationLogStore
from repositories.chat.summary_repository import SqlSummaryStore
from repositories.deployments.deployment_repository import SqlDeploymentStore
from repositories.embeddings.default_embedding_repository import SqlDefaultEmbeddingStore
from repositories.embeddings.embedding_repository import SqlDocumentEmbeddingCache, SqlEmbeddingUsageLedger
from repositories.evaluation.evaluation_repository import SqlEvaluationStore
from repositories.evaluation.generation_repository import SqlQuestionGenerationStore
from repositories.evaluation.passage_repository import SqlPassageSource
from repositories.evaluation.question_set_repository import SqlQuestionSetStore
from repositories.external_knowledge.external_api_repository import SqlExternalApiStore
from repositories.files.upload_limits_repository import SqlUploadLimitsStore
from repositories.http_credentials.credential_repository import SqlHttpCredentialStore
from repositories.ingestion.index_repository import SqlIndexStore
from repositories.knowledge.app_knowledge_repository import SqlAppKnowledgeStore
from repositories.knowledge.knowledge_repository import SqlKnowledgeStore
from repositories.knowledge_graph.graph_repository import SqlGraphStore
from repositories.managed_models.managed_model_repository import SqlSystemModelStore
from repositories.mcp.server_repository import SqlMcpServerStore
from repositories.providers.context_window_repository import SqlContextWindowStore
from repositories.providers.credential_repository import SqlCredentialStore
from repositories.providers.custom_provider_repository import SqlCustomProviderStore
from repositories.quotas.quota_repository import SqlQuotaStore
from repositories.rate_limits.rate_limit_repository import SqlRateLimitSource
from repositories.readiness.readiness_repository import SqlReadinessSource
from repositories.retrieval.search_repository import SqlSearchIndex
from repositories.sandbox.settings_repository import SqlSandboxSettingsStore
from repositories.setup_agent.setup_agent_repository import SqlSetupAgentStore
from repositories.system.system_repository import SqlSystemSettingStore, SqlWorkspaceDirectory
from repositories.tool_calls.execution_repository import SqlExecutionStore
from repositories.tool_policy.attachment_repository import SqlToolPolicyStore
from repositories.tools.app_tool_repository import SqlAppToolStore
from repositories.tools.credential_repository import SqlToolCredentialStore
from repositories.tools.import_repository import SqlToolImportStore
from repositories.tools.workflow_list_repository import SqlWorkflowListStore
from repositories.tools.workflow_tool_repository import SqlWorkflowToolStore
from repositories.widget.widget_repository import SqlEndUserStore, SqlPublicAppDirectory
from repositories.workflows.agent_repository import SqlWorkflowAgentStore
from repositories.workflows.chat_repository import SqlWorkflowChatStore
from repositories.workflows.question_repository import SqlChatQuestions
from repositories.workflows.request_repository import SqlWorkflowRequests
from repositories.workflows.resource_repository import SqlResourceStore
from repositories.workflows.run_repository import SqlWorkflowRunStore
from repositories.workflows.workflow_repository import SqlWorkflowStore
from services.accounts.members import MemberService
from services.accounts.password_reset import PasswordResetService
from services.accounts.profile import ProfileService
from services.accounts.registration import RegistrationService
from services.accounts.sessions import SessionService
from services.accounts.setup import SetupService
from services.admin_tools.service import AdminToolService, LateAdminTools, ProviderKeyHandler
from services.api_keys.service import ApiAdmissionService, ApiKeyService
from services.approvals.service import ApprovalService
from services.apps.deletion import AppDeletionService
from services.apps.service import AppService, PromptService
from services.audit.service import AuditService
from services.channels.chat import ChannelChatService, ChannelDeploymentLifecycle
from services.channels.contracts import ConnectionId
from services.channels.service import ConnectionService
from services.chat.compaction import ConversationMemory
from services.chat.logs import ConversationLogService
from services.chat.posts import ConversationPosts
from services.chat.service import ChatRunService, ChatService
from services.chat.usage import UsageService
from services.deployments.contracts import RateLimitCeilings
from services.deployments.service import DeploymentService
from services.embeddings.service import EmbeddingService
from services.evaluation.agent_answers import AgentAnswers
from services.evaluation.question_generation import QuestionGenerationService, QuestionGenerationWorker
from services.evaluation.runs import EvaluationRunService, QuestionSetService
from services.evaluation.service import EvaluationService
from services.evaluation.worker import EvaluationWorker
from services.external_knowledge.service import ExternalKnowledgeService
from services.files.service import FileService
from services.http_credentials.contracts import HttpCredentialId
from services.http_credentials.service import HttpCredentialService
from services.http_credentials.sign_in import HttpSignInService
from services.ingestion.indexing import IndexingService
from services.knowledge.app_knowledge import AppKnowledgeService
from services.knowledge.preview import ChunkPreviewService
from services.knowledge.service import KnowledgeService
from services.knowledge_graph.service import KnowledgeGraphService
from services.managed_models.contracts import SystemCredentialId
from services.managed_models.service import ManagedModelService
from services.mcp.connections import McpConnections
from services.mcp.contracts import McpLimits
from services.mcp.oauth import McpOAuthService
from services.mcp.run import McpToolService
from services.mcp.service import McpServerService
from services.providers.service import ProviderService
from services.providers.windows import ContextWindowService
from services.quotas.contracts import BYTES_PER_MB
from services.quotas.service import QuotaService
from services.rate_limits.service import RateLimitService
from services.readiness.service import ReadinessService
from services.retrieval.rerank import RerankService
from services.retrieval.service import RetrievalService
from services.sandbox.contracts import SandboxLimits
from services.sandbox.service import CodeSandboxService
from services.setup_agent.service import SetupAgentChatConfigs, SetupAgentService
from services.system.contracts import SystemLimits
from services.system.health import HealthService
from services.system.models import ModelPlugins, SystemModelService
from services.system.settings import SystemSettingsService
from services.system.workspaces import SystemWorkspaceService
from services.tool_calls.ledger import ToolLedger
from services.tool_policy.contracts import PolicyLimits
from services.tool_policy.run import RunToolsetService
from services.tool_policy.service import AppToolStates, ToolPolicyService
from services.tools.app_tools import AppToolLimits, AppToolService, LateNestedChat
from services.tools.custom import CustomToolLimits, CustomToolService
from services.tools.service import ToolService
from services.tools.trial import ToolTrialService
from services.tools.workflow_api import WorkflowApiService
from services.tools.workflow_tools import (
    TOOL_NAME_START,
    LateWorkflowStarter,
    WorkflowToolService,
    workflow_tool_settings,
)
from services.widget.admission import WidgetAdmissionService
from services.workflows.agents import WorkflowAgentService
from services.workflows.answers import PublicAnswers
from services.workflows.bots import WorkflowBotService
from services.workflows.chats import ChatAnswers, ChatReplies, WorkflowChatService
from services.workflows.listeners import WorkflowListeners
from services.workflows.packages import Choice, WorkflowPackages
from services.workflows.questions import ChatQuestions
from services.workflows.replies import ReplySignal
from services.workflows.requests import WorkflowRequestService
from services.workflows.resources import WorkflowResources
from services.workflows.run_contracts import RunLimits
from services.workflows.runs import WorkflowRunService
from services.workflows.service import WorkflowService
from services.workflows.steps import StepTools

RESUME_LOCK_MARGIN_SECONDS = 60
INDEXING_LOCK_SECONDS = 30 * 60
"""Longer than any indexing run; a crashed worker frees its document after this."""
LOST_WORKER_SECONDS = 24 * 60 * 60


SETUP_AGENT_TOOLS = (*ADMIN_TOOL_NAMES, "search_knowledge", "ask_user")


@dataclass(frozen=True, slots=True)
class ConsoleTransportSettings:
    """Values the Admin API transport needs; handlers never read settings directly."""

    cookie_secure: bool
    access_ttl: int
    refresh_ttl: int


@dataclass(frozen=True, slots=True)
class ChatTransportSettings:
    """Values the chat event stream needs; handlers never read settings directly."""

    ping_seconds: int
    idle_timeout_seconds: int


@dataclass(frozen=True, slots=True)
class Resources:
    """Process-wide connections, closed on shutdown."""

    engine: Engine
    redis: Redis
    async_redis: AsyncRedis

    async def aclose(self) -> None:
        self.engine.dispose()
        self.redis.close()
        await self.async_redis.aclose()


@dataclass(frozen=True, slots=True)
class ApplicationServices:
    """Every use case the transport layer and tasks may call, built once per process."""

    resources: Resources
    health: HealthService
    setup: SetupService
    sessions: SessionService
    members: MemberService
    password_reset: PasswordResetService
    profile: ProfileService
    system_settings: SystemSettingsService
    system_workspaces: SystemWorkspaceService
    system_models: SystemModelService
    quotas: QuotaService
    registration: RegistrationService
    providers: ProviderService
    context_windows: ContextWindowService
    connections: ConnectionService
    http_credentials: HttpCredentialService
    http_sign_in: HttpSignInService
    channel_lifecycle: ChannelDeploymentLifecycle
    channel_chat: ChannelChatService
    tools: ToolService
    tool_policies: ToolPolicyService
    tool_trials: ToolTrialService
    custom_tools: CustomToolService
    app_tools: AppToolService
    workflow_tools: WorkflowToolService
    code_sandbox: CodeSandboxService
    mcp_servers: McpServerService
    mcp_oauth: McpOAuthService
    mcp_tools: McpToolService
    apps: AppService
    app_deletion: AppDeletionService
    deployments: DeploymentService
    prompts: PromptService
    widget: WidgetAdmissionService
    chat: ChatService
    chat_runs: ChatRunService
    chat_memory: ConversationMemory
    approvals: ApprovalService
    setup_agent: SetupAgentService
    workflows: WorkflowService
    workflow_runs: WorkflowRunService
    workflow_listeners: WorkflowListeners
    workflow_answers: PublicAnswers
    workflow_replies: ReplySignal
    workflow_resources: WorkflowResources
    workflow_packages: WorkflowPackages
    workflow_requests: WorkflowRequestService
    audit: AuditService
    chat_transport: ChatTransportSettings
    readiness: ReadinessService
    api_keys: ApiKeyService
    api_admission: ApiAdmissionService
    workflow_api: WorkflowApiService
    workflow_chats: WorkflowChatService
    workflow_bots: WorkflowBotService
    usage: UsageService
    conversation_logs: ConversationLogService
    files: FileService
    embeddings: EmbeddingService
    evaluation: EvaluationService
    question_sets: QuestionSetService
    evaluation_runs: EvaluationRunService
    evaluation_worker: EvaluationWorker
    question_generation: QuestionGenerationService
    question_generation_worker: QuestionGenerationWorker
    knowledge: KnowledgeService
    knowledge_graphs: KnowledgeGraphService
    chunk_preview: ChunkPreviewService
    retrieval: RetrievalService
    rerank: RerankService
    external_knowledge: ExternalKnowledgeService
    app_knowledge: AppKnowledgeService
    indexing: IndexingService
    csrf: CsrfTokens
    console: ConsoleTransportSettings


def build_application_services(  # noqa: PLR0915 - the composition root wires every slice in one place
    settings: HarnessSettings,
) -> ApplicationServices:
    master_key = resolve_secret_key(settings)
    engine = build_engine(settings.SQLALCHEMY_DATABASE_URI)
    session_factory = build_session_factory(engine)
    redis = build_redis(settings.REDIS_URL)
    async_redis = build_async_redis(settings.REDIS_URL)

    hasher = Argon2PasswordHasher()
    login_limiter = RedisLoginLimiter(redis, settings.LOGIN_MAX_FAILURES, settings.LOGIN_LOCKOUT_SECONDS)
    outbound = GuardedOutboundHttp(build_outbound_policy(settings), build_resolver(settings))
    lent_models = ManagedModelService(
        store=SqlSystemModelStore(session_factory),
        cipher=AesGcmCredentialCipher(derive_key(master_key, "system-credentials")),
        clock=utcnow,
    )
    catalog, embedding_plugins, rerank_plugins = (
        build_plugin_catalog(outbound, lent_models),
        build_embedding_registry(outbound, lent_models),
        build_rerank_registry(outbound, lent_models),
    )
    app_store = SqlAppStore(session_factory)
    host_tokens = CompositeHostTokenVerifier(outbound)
    widget_tokens = JwtWidgetTokenCodec(
        derive_key(master_key, "widget-session"), settings.WIDGET_TOKEN_TTL_SECONDS, utcnow
    )
    chat_store = SqlChatStore(session_factory)
    run_events = RedisRunEventStream(redis, settings.CHAT_STREAM_RETENTION_SECONDS)
    stop_flags = RedisStopFlags(redis, settings.CHAT_STREAM_RETENTION_SECONDS)
    providers = ProviderService(
        catalog=catalog,
        store=SqlCredentialStore(session_factory),
        cipher=AesGcmCredentialCipher(derive_key(master_key, "provider-credentials")),
        custom=SqlCustomProviderStore(session_factory),
        model_overrides=SqlCredentialStore(session_factory),
        managed=lent_models,
    )
    accounts, system_settings, readers, context_windows = (
        SqlAccountStore(session_factory),
        SystemSettingsService(SqlSystemSettingStore(session_factory)),
        build_reader_registry(_optional_readers(settings)),
        ContextWindowService(catalog, SqlContextWindowStore(session_factory), lent_models.upstream),
    )
    limits = system_settings.limits
    embeddings = EmbeddingService(
        plugins=embedding_plugins,
        managed=lent_models,
        credentials=ProviderEmbeddingCredentials(providers),
        documents=SqlDocumentEmbeddingCache(session_factory),
        queries=RedisQueryEmbeddingCache(redis, settings.EMBEDDING_QUERY_CACHE_SECONDS),
        usage=SqlEmbeddingUsageLedger(session_factory),
        defaults=SqlDefaultEmbeddingStore(session_factory),
    )
    files = FileService(
        store=LocalFileStore(Path(settings.STORAGE_FILES_ROOT)),
        limits=SqlUploadLimitsStore(session_factory),
        read_ceiling=lambda: limits().max_file_mb * BYTES_PER_MB,
        new_id=new_id,
    )
    knowledge_store, app_knowledge_store = SqlKnowledgeStore(session_factory), SqlAppKnowledgeStore(session_factory)
    external_knowledge = ExternalKnowledgeService(
        store=SqlExternalApiStore(session_factory),
        gateway=HttpExternalGateway(outbound),
        cipher=AesGcmCredentialCipher(derive_key(master_key, "external-knowledge")),
    )
    rerank = RerankService(rerank_plugins, ProviderEmbeddingCredentials(providers), lent_models)
    graphs = _knowledge_graphs(
        settings,
        session_factory,
        redis,
        knowledge_store,
        embeddings,
        providers,
        PydanticAIChatRunner(catalog.build_model, outbound),
    )
    retrieval = RetrievalService(
        knowledge_bases=knowledge_store,
        apps=app_knowledge_store,
        index=SqlSearchIndex(session_factory),
        embedder=embeddings,
        external=external_knowledge,
        reranker=rerank,
        graph=graphs,
    )

    def rate_limit_ceilings() -> RateLimitCeilings:
        return RateLimitCeilings(**limits().rates.model_dump())

    rate_limits = RateLimitService(
        source=SqlRateLimitSource(session_factory),
        limiter=RedisSlidingWindowLimiter(redis),
        ceilings=rate_limit_ceilings,
        clock=utcnow,
        stale_run_seconds=settings.CHAT_STALE_RUN_SECONDS,
    )
    tool_credentials = SqlToolCredentialStore(session_factory)
    tool_cipher = AesGcmCredentialCipher(derive_key(master_key, "tool-credentials"))
    sandbox_key = settings.SANDBOX_API_KEY.get_secret_value() if settings.SANDBOX_API_KEY else None
    code_sandbox = CodeSandboxService(
        catalog=build_sandbox_catalog(
            MontySandbox(settings.SANDBOX_URL, sandbox_key, Path(settings.SANDBOX_KEY_FILE)),
            build_outbound_policy(settings).proxy_url,
        ),
        store=SqlSandboxSettingsStore(session_factory),
        credentials=tool_credentials,
        cipher=tool_cipher,
        ceilings=SandboxLimits(
            timeout_seconds=settings.SANDBOX_MAX_TIMEOUT_SECONDS,
            memory_mb=settings.SANDBOX_MAX_MEMORY_MB,
            output_chars=settings.SANDBOX_MAX_OUTPUT_CHARS,
        ),
    )
    mcp_connections = McpConnections(
        store=SqlMcpServerStore(session_factory),
        connector=SdkMcpConnector(outbound, settings.MCP_MAX_RESPONSE_BYTES),
        gateway=HttpMcpOAuthGateway(outbound, McpAddressChecker(outbound)),
        lock=RedisTokenLock(redis),
        cipher=AesGcmCredentialCipher(derive_key(master_key, "mcp-connections")),
        now=time.time,
        limits=McpLimits(
            max_servers=lambda: limits().mcp_servers_per_workspace,
            max_tools=settings.MCP_MAX_TOOLS_PER_SERVER,
            default_timeout_seconds=settings.MCP_TIMEOUT_SECONDS,
            max_timeout_seconds=settings.MCP_MAX_TIMEOUT_SECONDS,
            failed_runs_before_unreachable=settings.MCP_FAILED_RUNS_BEFORE_UNREACHABLE,
        ),
    )
    mcp_tools = McpToolService(mcp_connections)
    audit_log = SqlAuditLog(session_factory)
    audit = AuditService(log=audit_log, reader=audit_log)
    nested_chat = LateNestedChat()
    app_tool_store = SqlAppToolStore(session_factory)
    admin_db, admin_tools = SqlAdminTools(session_factory, ADMIN_TOOL_NAMES), LateAdminTools()
    app_tools = AppToolService(
        store=app_tool_store,
        chat=nested_chat,
        new_code=lambda: secrets.token_urlsafe(9),
        limits=AppToolLimits(max_depth=settings.APP_TOOL_MAX_DEPTH, timeout_seconds=settings.CHAT_RUN_TIMEOUT_SECONDS),
        admin_tools=admin_db,
    )
    workflow_starter = LateWorkflowStarter()
    workflow_tools = WorkflowToolService(
        store=SqlWorkflowToolStore(session_factory),
        workflows=workflow_starter,
        max_depth=settings.WORKFLOW_TOOL_MAX_DEPTH,
    )
    custom_tools = CustomToolService(
        store=SqlToolImportStore(session_factory),
        reader=SpecValidatorReader(),
        fetcher=GuardedDocumentFetcher(outbound),
        addresses=GuardedAddressChecker(outbound),
        caller=OpenApiOperationCaller(outbound, settings.TOOL_DOWNLOAD_MAX_BYTES),
        cipher=AesGcmCredentialCipher(derive_key(master_key, "tool-import-auth")),
        new_id=new_id,
        limits=CustomToolLimits(
            max_document_bytes=settings.TOOL_IMPORT_MAX_DOCUMENT_BYTES,
            max_operations=settings.TOOL_IMPORT_MAX_OPERATIONS,
        ),
    )
    tools = ToolService(
        catalog=build_tool_catalog(
            ToolPorts(outbound, retrieval, code_sandbox, settings.TOOL_DOWNLOAD_MAX_BYTES, admin=admin_tools)
        ),
        store=tool_credentials,
        cipher=tool_cipher,
        custom=(custom_tools, app_tools, workflow_tools, mcp_tools),
        custom_settings={TOOL_NAME_START: workflow_tool_settings(settings.APPROVAL_MAX_TIMEOUT_SECONDS)},
    )
    tool_policies = ToolPolicyService(
        store=SqlToolPolicyStore(session_factory),
        tools=tools,
        app_tools=app_tool_store,
        cipher=AesGcmCredentialCipher(derive_key(master_key, "app-tool-settings")),
        audit=audit_log,
        new_id=new_id,
        limits=PolicyLimits(
            max_tools_per_app=settings.APP_MAX_TOOLS,
            warn_above_tools=settings.APP_WARN_ABOVE_TOOLS,
            tool_timeout_seconds=settings.CHAT_TOOL_TIMEOUT_SECONDS,
            run_timeout_seconds=settings.CHAT_RUN_TIMEOUT_SECONDS,
            max_tool_calls=settings.CHAT_MAX_TOOL_CALLS_PER_RUN,
            calls_per_minute=settings.TOOL_CALLS_PER_MINUTE_CEILING,
            admin_approval_timeout_seconds=settings.APPROVAL_ADMIN_TIMEOUT_SECONDS,
            end_user_approval_timeout_seconds=settings.APPROVAL_END_USER_TIMEOUT_SECONDS,
            max_approval_timeout_seconds=settings.APPROVAL_MAX_TIMEOUT_SECONDS,
        ),
    )
    toolsets = RunToolsetService(
        tool_policies,
        mcp_tools,
        RedisSlidingWindowLimiter(redis),
        ToolLedger(SqlExecutionStore(session_factory)),
        channels=admin_db,
    )
    run_queue = CeleryRunQueue(settings.REDIS_URL)
    approvals = ApprovalService(
        store=SqlApprovalStore(session_factory),
        queue=run_queue,
        events=run_events,
        clock=utcnow,
        new_id=new_id,
        secrets={PROVIDER_KEY_HANDLER: ProviderKeyHandler(admin_db, providers)},
        workflows=workflow_starter,
    )
    setup_agent = _setup_agent_service(session_factory, settings, providers, tools, files, knowledge_store)
    public_apps, end_users, api_key_store, chat_memory = (
        SqlPublicAppDirectory(session_factory),
        SqlEndUserStore(session_factory),
        SqlApiKeyStore(session_factory),
        ConversationMemory(
            runs=chat_store,
            summaries=SqlSummaryStore(session_factory),
            configs=SetupAgentChatConfigs(SqlChatConfigSource(session_factory), setup_agent),
            credentials=ProviderServiceCredentials(providers),
            windows=context_windows,
            summarizer=PydanticAISummarizer(catalog.build_model, outbound),
            queue=run_queue,
            count_tokens=estimate_tokens,
        ),
    )
    chat_runs = ChatRunService(
        runs=WorkflowNotifyingRunStore(chat_store, run_ended := LateRunEnd()),
        configs=chat_memory.configs,
        credentials=chat_memory.credentials,
        model=PydanticAIChatRunner(
            catalog.build_model,
            outbound,
            ToolLimits(
                run_timeout_seconds=settings.CHAT_RUN_TIMEOUT_SECONDS,
                tool_timeout_seconds=settings.CHAT_TOOL_TIMEOUT_SECONDS,
                max_tool_calls=settings.CHAT_MAX_TOOL_CALLS_PER_RUN,
                result_max_chars=settings.TOOL_RESULT_MAX_CHARS,
                max_pending_approvals=settings.APPROVAL_MAX_PENDING_PER_RUN,
            ),
        ),
        knowledge=retrieval,
        events=run_events,
        stop_flags=stop_flags,
        clock=utcnow,
        nested=chat_store,
        toolsets=toolsets,
        pauses=approvals,
        lock=RedisRunLock(
            redis,
            timeout_seconds=settings.CHAT_RUN_TIMEOUT_SECONDS
            + settings.CHAT_TOOL_TIMEOUT_SECONDS
            + RESUME_LOCK_MARGIN_SECONDS,
        ),
        refusals=audit,
        windows=context_windows,
        count_tokens=estimate_tokens,
        memory=chat_memory,
    )
    nested_chat.use(chat_runs)
    chat_service = ChatService(
        conversations=chat_store,
        events=run_events,
        stop_flags=stop_flags,
        queue=run_queue,
        gate=rate_limits,
        waiter=AsyncRedisRunEventWaiter(async_redis),
        pauses=approvals,
    )
    connections, channel_lifecycle, channel_chat = _channel_slice(
        settings, limits, session_factory, redis, outbound, master_key, chat_service, approvals, run_events
    )
    workflow = _workflow_slice(
        settings,
        session_factory,
        redis,
        WorkflowParts(
            app_store=app_store,
            files=files,
            outbound=outbound,
            chat_runs=chat_runs,
            chat_store=chat_store,
            chat_queue=run_queue,
            tools=tools,
            retrieval=retrieval,
            knowledge_store=knowledge_store,
            audit=audit_log,
            connections=connections,
            http_credential_key=derive_key(master_key, "http-credentials"),
            answer_key=derive_key(master_key, "workflow-answers"),
            limits=limits,
            chat_waits=approvals.workflow_ended,
        ),
        run_ended,
    )
    workflow_starter.use(workflow.runs)
    scoring = EvaluationService(
        scorer=RagasScorer(
            catalog.build_model,
            outbound,
            max_concurrency=settings.EVALUATION_MAX_CONCURRENCY,
            policy=RetryPolicy(timeout_seconds=settings.EVALUATION_METRIC_TIMEOUT_SECONDS),
        ),
        credentials=ProviderJudgeCredentials(providers),
        embeddings=embeddings,
        managed=lent_models,
    )
    evaluation = _evaluation_slice(settings, limits, session_factory, redis, chat_runs, chat_store, scoring)
    generation = _generation_slice(
        settings,
        limits,
        session_factory,
        redis,
        PydanticAIQuestionWriter(
            catalog.build_model,
            outbound,
            RetryPolicy(timeout_seconds=settings.EVALUATION_METRIC_TIMEOUT_SECONDS),
        ),
        scoring,
        retrieval,
    )
    deployments = DeploymentService(
        store=SqlDeploymentStore(session_factory),
        accounts=accounts,
        key_validator=PyJwkSigningKeyValidator(),
        inspector=host_tokens,
        widget_tokens=widget_tokens,
        clock=utcnow,
        max_signing_keys=settings.DEPLOYMENT_MAX_SIGNING_KEYS,
        widget_token_ttl=settings.WIDGET_TOKEN_TTL_SECONDS,
        rate_limit_ceilings=rate_limit_ceilings,
        max_per_app=lambda: limits().deployments_per_agent,
        admin_tools=admin_db,
        channel_hooks=channel_lifecycle,
    )
    services = ApplicationServices(
        setup_agent=setup_agent,
        workflows=workflow.workflows,
        workflow_runs=workflow.runs,
        workflow_listeners=workflow.listeners,
        workflow_answers=workflow.answers,
        workflow_replies=AsyncRedisReplySignal(async_redis),
        workflow_resources=workflow.resources,
        workflow_packages=workflow.packages,
        workflow_requests=workflow.requests,
        resources=Resources(engine=engine, redis=redis, async_redis=async_redis),
        health=HealthService(name=settings.APP_NAME, version=settings.APP_VERSION),
        setup=SetupService(
            store=SqlSetupStore(session_factory),
            hasher=hasher,
            clock=utcnow,
            init_password=settings.INIT_PASSWORD.get_secret_value() if settings.INIT_PASSWORD else None,
            after_setup=setup_agent.ensure,
        ),
        sessions=SessionService(
            accounts=accounts,
            hasher=hasher,
            access_tokens=JwtAccessTokenCodec(
                derive_key(master_key, "admin-session"), settings.ACCESS_TOKEN_TTL_SECONDS, utcnow
            ),
            refresh_tokens=RedisRefreshTokenStore(redis, settings.REFRESH_TOKEN_TTL_SECONDS),
            limiter=login_limiter,
            clock=utcnow,
            access_ttl=settings.ACCESS_TOKEN_TTL_SECONDS,
            refresh_ttl=settings.REFRESH_TOKEN_TTL_SECONDS,
            timing_dummy_hash=hasher.hash(secrets.token_urlsafe(16)),
        ),
        members=MemberService(accounts=accounts, hasher=hasher),
        password_reset=PasswordResetService(accounts=accounts, hasher=hasher, limiter=login_limiter),
        profile=ProfileService(accounts),
        system_settings=system_settings,
        system_workspaces=SystemWorkspaceService(SqlWorkspaceDirectory(session_factory), utcnow),
        quotas=QuotaService(SqlQuotaStore(session_factory)),
        system_models=SystemModelService(
            plugins=ModelPlugins(catalog, embedding_plugins, rerank_plugins),
            store=SqlSystemModelStore(session_factory),
            cipher=lent_models.cipher,
            clock=utcnow,
            new_id=lambda: SystemCredentialId(new_id()),
        ),
        registration=RegistrationService(
            accounts=accounts,
            setup=SqlSetupStore(session_factory),
            hasher=hasher,
            limiter=RedisSlidingWindowLimiter(redis),
            settings=system_settings.sign_up,
            after_sign_up=setup_agent.ensure,
        ),
        providers=providers,
        context_windows=context_windows,
        connections=workflow.connections,
        http_credentials=workflow.http_credentials,
        http_sign_in=workflow.http_sign_in,
        channel_lifecycle=channel_lifecycle,
        channel_chat=replace(channel_chat, questions=workflow.questions),
        tools=tools,
        tool_policies=tool_policies,
        tool_trials=ToolTrialService(
            tools=tools, audit=audit_log, new_id=new_id, result_max_chars=settings.TOOL_RESULT_MAX_CHARS
        ),
        custom_tools=custom_tools,
        app_tools=app_tools,
        workflow_tools=workflow_tools,
        code_sandbox=code_sandbox,
        mcp_servers=McpServerService(
            connections=mcp_connections, addresses=McpAddressChecker(outbound), new_id=new_id, audit=audit_log
        ),
        mcp_oauth=McpOAuthService(
            connections=mcp_connections,
            sign_ins=RedisSignInStore(redis),
            new_secret=lambda: secrets.token_urlsafe(48),
            public_url=settings.PUBLIC_URL,
        ),
        mcp_tools=mcp_tools,
        apps=AppService(apps=app_store, catalog=catalog, providers=providers),
        app_deletion=AppDeletionService(
            store=SqlAppDeletionStore(session_factory),
            deployments=SqlDeploymentStore(session_factory),
            channels=channel_lifecycle,
            files=files,
            stop_flags=stop_flags,
            events=run_events,
            run_ended=run_ended,
            clock=utcnow,
        ),
        deployments=deployments,
        workflow_chats=workflow.chats,
        workflow_bots=WorkflowBotService(workflow.chat_store, deployments, connections, workflow.workflows),
        prompts=PromptService(prompts=SqlPromptStore(session_factory)),
        widget=WidgetAdmissionService(
            directory=public_apps,
            end_users=end_users,
            host_tokens=host_tokens,
            widget_tokens=widget_tokens,
            token_ttl=settings.WIDGET_TOKEN_TTL_SECONDS,
            gate=rate_limits,
        ),
        chat=replace(chat_service, workflows=workflow.chats.stop),
        chat_runs=chat_runs,
        chat_memory=chat_memory,
        approvals=approvals,
        audit=audit,
        chat_transport=ChatTransportSettings(
            ping_seconds=settings.CHAT_SSE_PING_SECONDS,
            idle_timeout_seconds=settings.CHAT_SSE_IDLE_TIMEOUT_SECONDS,
        ),
        readiness=ReadinessService(source=SqlReadinessSource(session_factory), tools=AppToolStates(tool_policies)),
        api_keys=ApiKeyService(store=api_key_store, max_keys=lambda: limits().api_keys_per_deployment),
        api_admission=ApiAdmissionService(
            store=api_key_store,
            directory=public_apps,
            end_users=end_users,
            host_tokens=host_tokens,
            clock=utcnow,
        ),
        workflow_api=WorkflowApiService(SqlWorkflowListStore(session_factory), workflow.runs, rate_limits),
        usage=UsageService(store=SqlUsageStore(session_factory), clock=utcnow),
        conversation_logs=ConversationLogService(SqlConversationLogStore(session_factory), approvals),
        files=files,
        embeddings=embeddings,
        evaluation=evaluation.scoring,
        question_sets=evaluation.question_sets,
        evaluation_runs=evaluation.runs,
        evaluation_worker=evaluation.worker,
        question_generation=generation.service,
        question_generation_worker=generation.worker,
        knowledge=KnowledgeService(
            store=knowledge_store,
            files=files,
            embeddings=embeddings,
            index_queue=CeleryIndexQueue(settings.REDIS_URL),
            readers=readers,
            progress=RedisIndexingProgressStore(redis, ttl_seconds=INDEXING_LOCK_SECONDS),
            cancels=RedisIndexingCancelStore(redis, ttl_seconds=INDEXING_LOCK_SECONDS),
            graphs=graphs.queue,
        ),
        knowledge_graphs=graphs,
        retrieval=retrieval,
        rerank=rerank,
        external_knowledge=external_knowledge,
        app_knowledge=AppKnowledgeService(
            store=app_knowledge_store,
            knowledge_bases=knowledge_store,
            max_per_app=settings.APP_MAX_KNOWLEDGE_BASES,
            rerankers=rerank,
        ),
        chunk_preview=ChunkPreviewService(store=knowledge_store, files=files.store, readers=readers),
        indexing=IndexingService(
            store=SqlIndexStore(session_factory),
            locks=RedisDocumentLock(redis, timeout_seconds=INDEXING_LOCK_SECONDS),
            files=files.store,
            readers=readers,
            embedder=embeddings,
            progress=RedisIndexingProgressStore(redis, ttl_seconds=INDEXING_LOCK_SECONDS),
            cancels=RedisIndexingCancelStore(redis, ttl_seconds=INDEXING_LOCK_SECONDS),
            lost_workers=RedisLostWorkerStore(redis, ttl_seconds=LOST_WORKER_SECONDS),
        ),
        csrf=CsrfTokens(derive_key(master_key, "admin-csrf")),
        console=ConsoleTransportSettings(
            cookie_secure=settings.COOKIE_SECURE,
            access_ttl=settings.ACCESS_TOKEN_TTL_SECONDS,
            refresh_ttl=settings.REFRESH_TOKEN_TTL_SECONDS,
        ),
    )
    return _with_admin_tools(services, admin_tools, admin_db, settings.PUBLIC_URL)


@dataclass(frozen=True, slots=True)
class _EvaluationSlice:
    scoring: EvaluationService
    question_sets: QuestionSetService
    runs: EvaluationRunService
    worker: EvaluationWorker


def _evaluation_slice(  # noqa: PLR0913 - composition root helper wiring the evaluation slice
    settings: HarnessSettings,
    limits: Callable[[], SystemLimits],
    session_factory: sessionmaker[Session],
    redis: Redis,
    chat_runs: ChatRunService,
    conversations: SqlChatStore,
    scoring: EvaluationService,
) -> _EvaluationSlice:
    question_sets, store = SqlQuestionSetStore(session_factory), SqlEvaluationStore(session_factory)
    queue = CeleryEvaluationQueue(settings.REDIS_URL)
    return _EvaluationSlice(
        scoring=scoring,
        question_sets=QuestionSetService(question_sets, Spreadsheets(), lambda: limits().questions_per_set),
        runs=EvaluationRunService(
            store=store,
            question_sets=question_sets,
            scoring=scoring,
            agents=SqlChatConfigSource(session_factory),
            credentials=chat_runs.credentials,
            queue=queue,
            workbooks=Spreadsheets(),
            max_active=lambda: limits().evaluations_at_once,
        ),
        worker=EvaluationWorker(
            store=store,
            agents=AgentAnswers(chat_runs, conversations),
            scoring=scoring,
            lock=RedisEvaluationLock(redis),
            queue=queue,
            parallel=settings.EVALUATION_PARALLEL_ROWS,
        ),
    )


@dataclass(frozen=True, slots=True)
class _GenerationSlice:
    service: QuestionGenerationService
    worker: QuestionGenerationWorker


def _generation_slice(  # noqa: PLR0913 - composition root helper wiring the generation of question sets
    settings: HarnessSettings,
    limits: Callable[[], SystemLimits],
    session_factory: sessionmaker[Session],
    redis: Redis,
    writer: PydanticAIQuestionWriter,
    models: EvaluationService,
    retrieval: RetrievalService,
) -> _GenerationSlice:
    store, evaluations = SqlQuestionGenerationStore(session_factory), SqlEvaluationStore(session_factory)
    passages, queue = SqlPassageSource(session_factory), CeleryGenerationQueue(settings.REDIS_URL)
    return _GenerationSlice(
        service=QuestionGenerationService(
            store=store,
            question_sets=SqlQuestionSetStore(session_factory),
            evaluations=evaluations,
            passages=passages,
            apps=retrieval.apps,
            knowledge_bases=retrieval.knowledge_bases,
            models=models,
            queue=queue,
            max_questions=lambda: limits().questions_per_set,
            max_active=lambda: limits().evaluations_at_once,
        ),
        worker=QuestionGenerationWorker(
            store=store,
            evaluations=evaluations,
            passages=passages,
            writer=writer,
            search=retrieval,
            models=models,
            agents=SqlChatConfigSource(session_factory),
            lock=RedisGenerationLock(redis),
            queue=queue,
            parallel=settings.EVALUATION_PARALLEL_ROWS,
        ),
    )


def _knowledge_graphs(  # noqa: PLR0913 - composition root helper wiring the knowledge graph slice
    settings: HarnessSettings,
    session_factory: sessionmaker[Session],
    redis: Redis,
    knowledge_store: SqlKnowledgeStore,
    embeddings: EmbeddingService,
    providers: ProviderService,
    reader: PydanticAIChatRunner,
) -> KnowledgeGraphService:
    database = DatabaseAddress(
        settings.DB_HOST,
        settings.DB_PORT,
        settings.DB_USERNAME,
        settings.DB_PASSWORD.get_secret_value(),
        settings.DB_DATABASE,
    )
    return KnowledgeGraphService(
        knowledge_bases=knowledge_store,
        store=SqlGraphStore(session_factory),
        engine=LightRagEngine(database, session_factory, ChatPassageReader(reader, providers), embeddings),
        lock=RedisGraphLock(redis),
        queue=CeleryGraphQueue(settings.REDIS_URL),
        models=providers,
    )


def _channel_slice(  # noqa: PLR0913 - composition root helper wiring the channels slice
    settings: HarnessSettings,
    limits: Callable[[], SystemLimits],
    session_factory: sessionmaker[Session],
    redis: Redis,
    outbound: GuardedOutboundHttp,
    master_key: str,
    chat: ChatService,
    approvals: ApprovalService,
    run_events: RedisRunEventStream,
) -> tuple[ConnectionService, ChannelDeploymentLifecycle, ChannelChatService]:
    seen_chats = SqlChannelSeenChatStore(session_factory)
    deployments = SqlChannelDeploymentStore(session_factory)
    state = RedisChannelState(redis)
    holder: list[ChannelDeploymentLifecycle] = []

    def on_credentials_changed(ws: WorkspaceId, cid: ConnectionId) -> None:
        if holder:
            holder[0].reconnect_connection(ws, cid)

    connections = ConnectionService(
        catalog=build_channel_catalog(outbound),
        store=SqlConnectionStore(session_factory),
        cipher=AesGcmCredentialCipher(derive_key(master_key, "channel-connections")),
        usages=SqlConnectionUsages(session_factory),
        new_id=lambda: ConnectionId(new_id()),
        max_per_workspace=lambda: limits().channels_per_workspace,
        seen_chats=seen_chats,
        on_credentials_changed=on_credentials_changed,
    )
    lifecycle = ChannelDeploymentLifecycle(
        connections=connections, deployments=deployments, state=state, public_url=settings.PUBLIC_URL
    )
    holder.append(lifecycle)
    channel_chat = ChannelChatService(
        connections=connections,
        deployments=deployments,
        seen_chats=seen_chats,
        state=state,
        chat=chat,
        approvals=approvals,
        events=run_events,
        clock=utcnow,
        inbound_queue=CeleryChannelQueue(settings.REDIS_URL),
    )
    return connections, lifecycle, channel_chat


def _setup_agent_service(  # noqa: PLR0913 - the stores the Setup Agent is installed through
    session_factory: sessionmaker[Session],
    settings: HarnessSettings,
    providers: ProviderService,
    tools: ToolService,
    files: FileService,
    knowledge_store: SqlKnowledgeStore,
) -> SetupAgentService:
    """The Setup Agent's shipped bundle: `assets/setup_agent/prompt.md` and the user guide (spec P4-03)."""
    api_root = Path(__file__).resolve().parents[1]
    bundle = bundle_source(
        api_root / "assets" / "setup_agent" / "prompt.md",
        (api_root / "guide", api_root.parent / "guide"),
        SETUP_AGENT_TOOLS,
        tools.definitions,
    )
    return SetupAgentService(
        store=SqlSetupAgentStore(session_factory),
        prompts=SqlPromptStore(session_factory),
        deployments=SqlDeploymentStore(session_factory),
        tools=SqlToolPolicyStore(session_factory),
        knowledge=knowledge_store,
        app_knowledge=SqlAppKnowledgeStore(session_factory),
        files=files.store,
        index_queue=CeleryIndexQueue(settings.REDIS_URL),
        models=ProviderModelOptions(providers),
        bundle=bundle,
        new_id=new_id,
        new_code=lambda: secrets.token_urlsafe(9),
    )


def _with_admin_tools(
    services: ApplicationServices, late: LateAdminTools, callers: SqlAdminTools, public_url: str | None
) -> ApplicationServices:
    """The admin tools' service is built last: it calls the Admin UI's own use cases (spec P4-02)."""
    late.use(_admin_tool_service(services, callers, public_url))
    return services


def _admin_tool_service(
    services: ApplicationServices, callers: SqlAdminTools, public_url: str | None
) -> AdminToolService:
    return AdminToolService(
        callers=callers,
        apps=services.apps,
        prompts=services.prompts,
        providers=services.providers,
        knowledge=services.knowledge,
        app_knowledge=services.app_knowledge,
        deployments=services.deployments,
        readiness=services.readiness,
        public_url=public_url,
    )


def _optional_readers(settings: HarnessSettings) -> OptionalReaders:
    def secret(value: SecretStr | None) -> str | None:
        return value.get_secret_value() if value is not None else None

    return OptionalReaders(
        docling_url=settings.DOCLING_SERVE_URL,
        docling_api_key=secret(settings.DOCLING_SERVE_API_KEY),
        docling_ocr_languages=settings.DOCLING_OCR_LANGUAGES,
        docling_ocr_preset=settings.DOCLING_OCR_PRESET,
        docling_timeout_seconds=settings.DOCLING_TIMEOUT_SECONDS,
        unstructured_url=settings.UNSTRUCTURED_API_URL,
        unstructured_api_key=secret(settings.UNSTRUCTURED_API_KEY),
        unstructured_languages=settings.UNSTRUCTURED_LANGUAGES,
        unstructured_timeout_seconds=settings.UNSTRUCTURED_TIMEOUT_SECONDS,
    )


def _run_limits(settings: HarnessSettings, limits: Callable[[], SystemLimits]) -> RunLimits:
    return RunLimits(
        max_items=settings.WORKFLOW_MAX_FOR_EACH_ITEMS,
        max_body_bytes=settings.WORKFLOW_MAX_PAYLOAD_MB * 1024 * 1024,
        max_working_seconds=settings.WORKFLOW_RUN_MAX_SECONDS,
        max_queued=settings.WORKFLOW_MAX_QUEUED_RUNS,
        retry_seconds=settings.WORKFLOW_RETRY_SECONDS,
        reuse_runs=settings.WORKFLOW_TEST_REUSE_RUNS,
        retry_max_seconds=settings.WORKFLOW_RETRY_MAX_SECONDS,
        send_retry_seconds=settings.WORKFLOW_SEND_RETRY_SECONDS,
        requeue_after_seconds=settings.WORKFLOW_REQUEUE_SECONDS,
        retention_days=lambda: limits().workflow_run_days,
        webhook_calls_per_minute=settings.WORKFLOW_WEBHOOK_CALLS_PER_MINUTE,
    )


@dataclass(frozen=True, slots=True)
class WorkflowParts:
    """What workflows reuse from the rest of the harness."""

    files: FileService
    app_store: SqlAppStore
    outbound: GuardedOutboundHttp

    chat_runs: ChatRunService
    chat_store: SqlChatStore
    chat_queue: CeleryRunQueue
    tools: ToolService
    retrieval: RetrievalService
    knowledge_store: SqlKnowledgeStore
    audit: SqlAuditLog
    connections: ConnectionService
    http_credential_key: bytes
    answer_key: bytes
    limits: Callable[[], SystemLimits]
    chat_waits: Callable[[UUID], None]
    """Told that a workflow run an agent started has ended."""


@dataclass(frozen=True, slots=True)
class WorkflowSlice:
    workflows: WorkflowService
    resources: WorkflowResources
    packages: WorkflowPackages
    runs: WorkflowRunService
    requests: WorkflowRequestService
    connections: ConnectionService
    """Built with the workflows because Send nodes deliver through it (spec P4-08)."""
    chats: WorkflowChatService
    chat_store: SqlWorkflowChatStore
    questions: ChatQuestions
    http_credentials: HttpCredentialService
    http_sign_in: HttpSignInService
    listeners: WorkflowListeners
    answers: PublicAnswers


def _workflow_slice(
    settings: HarnessSettings,
    session_factory: sessionmaker[Session],
    redis: Redis,
    parts: WorkflowParts,
    run_ended: LateRunEnd,
) -> WorkflowSlice:
    """Workflows, their runs, and what they ask people (spec P4-05). Runs move in workers, one worker per run at a
    time; a chat run that ends queues the workflow run waiting on it (`run_ended`)."""
    store = SqlWorkflowStore(session_factory)
    limits = CeilingWorkflowLimits(settings.WORKFLOW_MAX_NODES, settings.WORKFLOW_MIN_SCHEDULE_MINUTES)
    schedules = CroniterSchedules()
    requests = SqlWorkflowRequests(session_factory)
    queue = CeleryWorkflowQueue(settings.REDIS_URL)
    run_store = SqlWorkflowRunStore(session_factory)
    agents = WorkflowAgentService(
        store=SqlWorkflowAgentStore(session_factory),
        nested=parts.chat_store,
        runs=parts.chat_store,
        queue=parts.chat_queue,
        prompts=SqlPromptStore(session_factory),
        attachments=SqlToolPolicyStore(session_factory),
        tools=parts.tools,
        new_id=new_id,
        stop_flags=parts.chat_runs.stop_flags,
        pauses=parts.chat_runs.pauses,
    )
    http_cipher = AesGcmCredentialCipher(parts.http_credential_key)
    http_credentials = HttpCredentialService(
        store=SqlHttpCredentialStore(session_factory),
        cipher=http_cipher,
        new_id=lambda: HttpCredentialId(new_id()),
        max_per_workspace=lambda: parts.limits().http_credentials_per_workspace,
    )
    tokens = ClientTokens(
        parts.outbound,
        parts.outbound,
        RedisTokenStore(redis, http_cipher),
        keeper=http_credentials,
        lock=RedisRenewalLock(redis).hold,
    )
    http_sign_in = HttpSignInService(
        credentials=http_credentials,
        sign_ins=RedisHttpSignInStore(redis),
        tokens=tokens,
        new_secret=lambda: secrets.token_urlsafe(48),
        public_url=settings.PUBLIC_URL,
    )
    web = GuardedResourceHttp(parts.outbound, parts.outbound, settings.TOOL_DOWNLOAD_MAX_BYTES, tokens)
    resources = WorkflowResources(
        SqlResourceStore(session_factory),
        parts.files.store,
        web,
        _run_limits(settings, parts.limits),
        lambda: parts.files.ceiling_bytes,
        Spreadsheets(),
        BuiltinReader(),
        http_credentials,
    )
    chat_messages = SqlWorkflowChatStore(session_factory)
    channel_queue = CeleryChannelQueue(settings.REDIS_URL)
    answers = ChatAnswers(
        store=chat_messages,
        runs=parts.chat_store,
        events=parts.chat_runs.events,
        queue=parts.chat_queue,
        deliver=channel_queue.enqueue_deliver_run,
        stopped=parts.chat_runs.stop_flags.is_stop_requested,
        clock=utcnow,
    )
    # `runs` is built below, from `steps`.
    public_answers = PublicAnswers(
        requests, parts.answer_key, settings.PUBLIC_URL, lambda request: runs.continue_after(request), utcnow
    )
    steps = StepTools(
        resources=resources,
        answer_link=public_answers.link,
        models=ChatWorkflowModels(parts.chat_runs.model, parts.chat_runs.credentials),
        tools=ServiceWorkflowTools(parts.tools, parts.audit),
        knowledge=RetrievalWorkflowKnowledge(parts.retrieval),
        limits=_run_limits(settings, parts.limits),
        agents=agents,
        requests=requests,
        clock=utcnow,
        channels=ConnectionWorkflowChannels(parts.connections),
        chats=ChatReplies(
            chat_messages, SqlChannelDeploymentStore(session_factory), parts.chat_store, answers, run_store
        ),
        later=queue.enqueue_later,
        replies=run_store.reply,
        woken=RedisReplyBell(redis),
    )
    runs = WorkflowRunService(
        workflows=store,
        runs=run_store,
        queue=queue,
        lock=RedisRunLock(
            redis, settings.WORKFLOW_RUN_MAX_SECONDS + RESUME_LOCK_MARGIN_SECONDS, WORKFLOW_RUN_LOCK_PREFIX
        ),
        steps=steps,
        graph_limits=limits,
        audit=parts.audit,
        clock=utcnow,
        schedules=schedules,
        limiter=RedisSlidingWindowLimiter(redis),
        chats=parts.chat_waits,
        posts=ConversationPosts(parts.chat_store, channel_queue.enqueue_deliver_post),
        answers=answers,
    )
    run_ended.target = runs.continue_after
    questions = ChatQuestions(SqlChatQuestions(session_factory), runs.continue_after)
    workflows = WorkflowService(
        store=store,
        limits=limits,
        audit=parts.audit,
        schedules=schedules,
        clock=utcnow,
        public_url=settings.PUBLIC_URL,
    )

    def choices(caller: AdminCaller) -> list[Choice]:
        return [
            *(
                Choice(id=str(a.id), name=a.settings.name, kind="agent_id")
                for a in parts.app_store.list_apps(caller.workspace_id)
            ),
            *(
                Choice(id=str(k.id), name=k.settings.name, kind="knowledge_base_ids")
                for k in parts.knowledge_store.list_knowledge_bases(caller.workspace_id)
            ),
            *(
                Choice(id=tool.name, name=tool.name, kind="tool")
                for tool in parts.tools.definitions(caller.workspace_id)
                if tool.admin is None
            ),
            *(
                Choice(id=str(v.record.id), name=v.record.name, kind="connection_id", channel=v.record.channel)
                for v in parts.connections.all(caller)
            ),
            *(
                Choice(id=str(v.record.id), name=v.record.name, kind="credential_id")
                for v in http_credentials.all(caller)
            ),
            *(Choice(id=str(t.id), name=t.name, kind="table_id") for t in resources.store.tables(caller.workspace_id)),
            *(
                Choice(id=str(w.id), name=w.name, kind="workflow_id")
                for w in workflows.all(caller)
                if w.published_version
            ),
        ]

    listeners = WorkflowListeners(
        workflows=store,
        runs=runs,
        credentials=http_credentials,
        source=HttpEventSource(web, settings.WORKFLOW_MAX_PAYLOAD_MB * 1024 * 1024),
        states=RedisListenerStates(redis),
        clock=utcnow,
    )
    return WorkflowSlice(
        listeners=listeners,
        answers=public_answers,
        workflows=workflows,
        resources=resources,
        packages=WorkflowPackages(workflows, store, choices, settings.WORKFLOW_PACKAGE_MAX_BYTES),
        runs=runs,
        requests=WorkflowRequestService(inbox=requests, continue_after=runs.continue_after, clock=utcnow),
        chats=WorkflowChatService(chat_messages, runs, answers, questions),
        questions=questions,
        chat_store=chat_messages,
        connections=parts.connections,
        http_credentials=http_credentials,
        http_sign_in=http_sign_in,
    )
