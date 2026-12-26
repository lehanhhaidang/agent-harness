"""Translate application errors of the console slices into HTTP responses with stable error codes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from services.accounts.contracts import (
    AccountsError,
    EmailTakenError,
    ForbiddenError,
    InitPasswordRequiredError,
    InvalidCredentialsError,
    InvalidSessionError,
    LoginLockedError,
    MemberNotFoundError,
    SetupAlreadyDoneError,
    SignUpDisabledError,
    TooManySignUpsError,
    WorkspaceLockedError,
    WrongPasswordError,
)
from services.apps.contracts import (
    AppNameTakenError,
    AppNotFoundError,
    AppsError,
    EmptyPromptError,
    InvalidAppSettingsError,
    PromptConflictError,
    PromptVersionNotFoundError,
)
from services.apps.deletion import AppInUseError
from services.channels.contracts import (
    ChannelRefusedError,
    ChannelsError,
    ChannelUnreachableError,
    ConnectionCredentialsInvalidError,
    ConnectionExistsError,
    ConnectionInUseError,
    ConnectionLimitReachedError,
    ConnectionNameTakenError,
    ConnectionNotFoundError,
    InvalidConnectionError,
    UnknownChannelError,
)
from services.deployments.contracts import (
    AdminToolsAttachedError,
    ChannelConnectError,
    ChannelConnectionInUseError,
    ConsoleAdminsOnlyError,
    ConsoleReservedError,
    DeploymentLimitReachedError,
    DeploymentNotFoundError,
    DeploymentsError,
    InvalidDeploymentKindError,
    InvalidDeploymentSettingsError,
    InvalidRateLimitsError,
    InvalidSigningKeyError,
    LimitAboveCeilingError,
    PublicHttpsRequiredError,
    SigningKeyConflictError,
    SigningKeyLimitReachedError,
    SigningKeyNotFoundError,
)
from services.evaluation.contracts import InvalidEvaluationRequestError
from services.evaluation.run_contracts import (
    EvaluationActiveError,
    EvaluationAgentNotFoundError,
    EvaluationAgentNotReadyError,
    EvaluationNotFoundError,
    EvaluationsError,
    InvalidEvaluationError,
    InvalidQuestionFileError,
    KnowledgeEmptyError,
    MissingExpectedAnswersError,
    QuestionNotFoundError,
    QuestionSetEmptyError,
    QuestionSetFullError,
    QuestionSetGeneratingError,
    QuestionSetNameTakenError,
    QuestionSetNotFoundError,
    QuestionSetNotReadyError,
    TooManyEvaluationsError,
)
from services.external_knowledge.contracts import (
    ExternalApiInUseError,
    ExternalApiNameTakenError,
    ExternalApiNotFoundError,
    ExternalCallError,
    ExternalKnowledgeError,
    InvalidExternalApiError,
)
from services.files.contracts import (
    EmptyFileError,
    FileContentMismatchError,
    FilesError,
    FileTooLargeError,
    FileTypeNotAllowedError,
    FileUnpacksTooLargeError,
    InvalidUploadLimitsError,
)
from services.http_credentials.contracts import (
    HttpCredentialInUseError,
    HttpCredentialLimitError,
    HttpCredentialNameTakenError,
    HttpCredentialNotFoundError,
    HttpCredentialSecretNeededError,
    HttpCredentialsError,
    InvalidHttpCredentialError,
    SignInAddressMissingError,
)
from services.knowledge.contracts import (
    DocumentNotFoundError,
    ExternalKnowledgeBaseError,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseNameTakenError,
    KnowledgeBaseNotFoundError,
    KnowledgeError,
    PendingFileNotFoundError,
    PreviewBusyError,
    PropertyFieldHasValuesError,
    PropertyFieldInUseError,
    PropertyFieldsChangedError,
    SegmentNotFoundError,
    UnreadableFileError,
)
from services.knowledge_graph.contracts import InvalidGraphSettingsError
from services.mcp.contracts import (
    InvalidMcpServerError,
    McpClientIdNeededError,
    McpHandshakeError,
    McpIssuerMismatchError,
    McpNeedsAuthError,
    McpOAuthDiscoveryError,
    McpOAuthError,
    McpServerExistsError,
    McpServerLimitError,
    McpServerNotFoundError,
    McpSignInExpiredError,
    McpToolChangedError,
    McpTooManyToolsError,
    PublicUrlNotSetError,
)
from services.providers.contracts import (
    CredentialsNotConfiguredError,
    CustomProviderNotFoundError,
    CustomProviderSlugTakenError,
    InvalidCredentialsInputError,
    ModelNotAvailableError,
    ProviderManagedError,
    ProvidersError,
    SecretNeededForNewAddressError,
    UnknownProviderError,
)
from services.quotas.contracts import (
    AgentQuotaReachedError,
    DocumentQuotaReachedError,
    KnowledgeBaseQuotaReachedError,
    QuotaReachedError,
    StorageQuotaReachedError,
)
from services.sandbox.contracts import InvalidSandboxSettingsError, UnknownSandboxProviderError
from services.setup_agent.contracts import ProviderNotConfiguredError, SetupAgentError
from services.system.contracts import (
    ManagedModelInUseError,
    ManagedModelNotFoundError,
    ManagedNameReservedError,
    NameTakenError,
    OwnWorkspaceError,
    SystemAdminError,
    SystemAreaHiddenError,
    SystemCredentialInUseError,
    SystemCredentialNotFoundError,
    UnsupportedModelKindError,
    WorkspaceNotFoundError,
)
from services.tool_policy.contracts import (
    AppToolLimitError,
    EndUserApprovalNeedsIdentityError,
    InvalidConditionError,
    InvalidToolPolicyError,
    ToolAlreadyAttachedError,
    ToolNotAttachedError,
    ToolNotAvailableError,
)
from services.tools.app_tools import AppHasAdminToolsError, AppToolInvalidError, AppToolNotFoundError
from services.tools.contracts import (
    InvalidToolSettingsError,
    ToolCredentialsNotConfiguredError,
    ToolsError,
    UnknownToolError,
    UnknownToolPluginError,
)
from services.tools.custom_contracts import (
    HttpToolInvalidError,
    InvalidAuthError,
    OpenApiFetchError,
    OpenApiInvalidError,
    OpenApiNoOperationsError,
    OpenApiTooLargeError,
    OpenApiTooManyOperationsError,
    ToolImportNotFoundError,
    ToolNameTakenError,
    ToolUrlBlockedError,
)
from services.tools.trial import ToolNeedsChatError
from services.tools.workflow_api import IdempotencyKeyReusedError
from services.tools.workflow_tools import (
    WorkflowAlreadyToolError,
    WorkflowToolInvalidError,
    WorkflowToolNotFoundError,
)
from services.workflows.contracts import (
    DraftConflictError,
    InvalidGraphError,
    InvalidWorkflowError,
    InvalidWorkflowNameError,
    NotPublishedError,
    VersionNotFoundError,
    WorkflowInUseError,
    WorkflowNameTakenError,
    WorkflowNotFoundError,
    WorkflowOffError,
    WorkflowsError,
)
from services.workflows.request_contracts import AlreadyDecidedError, InvalidAnswerError, RequestNotFoundError
from services.workflows.run_contracts import (
    InvalidInputsError,
    RunNotFoundError,
    TooManyRunsError,
    WebhookBodyError,
    WebhookNotFoundError,
)
from services.workflows.testing import TestProblemError

ConsoleError = (
    SetupAgentError
    | ChannelsError
    | HttpCredentialsError
    | AccountsError
    | SystemAdminError
    | ProvidersError
    | ToolsError
    | AppsError
    | DeploymentsError
    | KnowledgeError
    | FilesError
    | ExternalKnowledgeError
    | WorkflowsError
    | EvaluationsError
    | InvalidEvaluationRequestError
    | QuotaReachedError
)
_CONSOLE_ERRORS = (
    SetupAgentError,
    ChannelsError,
    HttpCredentialsError,
    AccountsError,
    SystemAdminError,
    ProvidersError,
    ToolsError,
    AppsError,
    DeploymentsError,
    KnowledgeError,
    FilesError,
    ExternalKnowledgeError,
    WorkflowsError,
    EvaluationsError,
    InvalidEvaluationRequestError,
    QuotaReachedError,
)

_STATUS_AND_CODE: dict[type[Exception], tuple[int, str]] = {
    UnknownChannelError: (status.HTTP_404_NOT_FOUND, "unknown_channel"),
    ConnectionNotFoundError: (status.HTTP_404_NOT_FOUND, "connection_not_found"),
    InvalidConnectionError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_connection"),
    ConnectionNameTakenError: (status.HTTP_409_CONFLICT, "connection_name_taken"),
    ConnectionCredentialsInvalidError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "connection_credentials_invalid"),
    ChannelUnreachableError: (status.HTTP_502_BAD_GATEWAY, "channel_unreachable"),
    ChannelRefusedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "channel_refused"),
    ConnectionExistsError: (status.HTTP_409_CONFLICT, "connection_exists"),
    ConnectionInUseError: (status.HTTP_409_CONFLICT, "connection_in_use"),
    ConnectionLimitReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "connection_limit_reached"),
    HttpCredentialNotFoundError: (status.HTTP_404_NOT_FOUND, "http_credential_not_found"),
    HttpCredentialNameTakenError: (status.HTTP_409_CONFLICT, "http_credential_name_taken"),
    HttpCredentialInUseError: (status.HTTP_409_CONFLICT, "http_credential_in_use"),
    HttpCredentialLimitError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "http_credential_limit_reached"),
    HttpCredentialSecretNeededError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "http_credential_secret_needed"),
    SignInAddressMissingError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "public_url_not_set"),
    InvalidHttpCredentialError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_http_credential"),
    SetupAlreadyDoneError: (status.HTTP_409_CONFLICT, "setup_already_done"),
    InitPasswordRequiredError: (status.HTTP_403_FORBIDDEN, "init_password_required"),
    InvalidCredentialsError: (status.HTTP_401_UNAUTHORIZED, "invalid_credentials"),
    WorkspaceLockedError: (status.HTTP_403_FORBIDDEN, "workspace_locked"),
    SystemAreaHiddenError: (status.HTTP_404_NOT_FOUND, "not_found"),
    WorkspaceNotFoundError: (status.HTTP_404_NOT_FOUND, "workspace_not_found"),
    SystemCredentialNotFoundError: (status.HTTP_404_NOT_FOUND, "system_credential_not_found"),
    SystemCredentialInUseError: (status.HTTP_409_CONFLICT, "system_credential_in_use"),
    ManagedModelNotFoundError: (status.HTTP_404_NOT_FOUND, "managed_model_not_found"),
    ManagedModelInUseError: (status.HTTP_409_CONFLICT, "managed_model_in_use"),
    ManagedNameReservedError: (status.HTTP_409_CONFLICT, "managed_name_reserved"),
    AgentQuotaReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "agent_quota_reached"),
    KnowledgeBaseQuotaReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "knowledge_base_quota_reached"),
    DocumentQuotaReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "document_quota_reached"),
    StorageQuotaReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "storage_quota_reached"),
    NameTakenError: (status.HTTP_409_CONFLICT, "name_taken"),
    UnsupportedModelKindError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "unsupported_model_kind"),
    ProviderManagedError: (status.HTTP_403_FORBIDDEN, "provider_managed"),
    ModelNotAvailableError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "model_not_available"),
    OwnWorkspaceError: (status.HTTP_409_CONFLICT, "own_workspace"),
    WrongPasswordError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "wrong_password"),
    LoginLockedError: (status.HTTP_429_TOO_MANY_REQUESTS, "login_locked"),
    InvalidSessionError: (status.HTTP_401_UNAUTHORIZED, "invalid_session"),
    ForbiddenError: (status.HTTP_403_FORBIDDEN, "forbidden"),
    SignUpDisabledError: (status.HTTP_403_FORBIDDEN, "sign_up_disabled"),
    TooManySignUpsError: (status.HTTP_429_TOO_MANY_REQUESTS, "too_many_sign_ups"),
    EmailTakenError: (status.HTTP_409_CONFLICT, "email_taken"),
    MemberNotFoundError: (status.HTTP_404_NOT_FOUND, "member_not_found"),
    UnknownProviderError: (status.HTTP_404_NOT_FOUND, "unknown_provider"),
    CustomProviderNotFoundError: (status.HTTP_404_NOT_FOUND, "custom_provider_not_found"),
    CustomProviderSlugTakenError: (status.HTTP_409_CONFLICT, "custom_provider_exists"),
    CredentialsNotConfiguredError: (status.HTTP_404_NOT_FOUND, "credentials_not_configured"),
    SecretNeededForNewAddressError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "secret_needed_for_new_address"),
    InvalidCredentialsInputError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_credentials_input"),
    UnknownToolPluginError: (status.HTTP_404_NOT_FOUND, "tool_plugin_not_found"),
    UnknownToolError: (status.HTTP_404_NOT_FOUND, "tool_not_found"),
    ToolCredentialsNotConfiguredError: (status.HTTP_404_NOT_FOUND, "credentials_not_configured"),
    InvalidToolSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_tool_settings"),
    OpenApiInvalidError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "openapi_invalid"),
    OpenApiNoOperationsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "openapi_no_operations"),
    OpenApiTooManyOperationsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "openapi_too_many_operations"),
    OpenApiTooLargeError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "openapi_too_large"),
    OpenApiFetchError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "openapi_fetch_failed"),
    ToolUrlBlockedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "blocked_address"),
    HttpToolInvalidError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "http_tool_invalid"),
    InvalidAuthError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_auth"),
    ToolImportNotFoundError: (status.HTTP_404_NOT_FOUND, "tool_import_not_found"),
    ToolNameTakenError: (status.HTTP_409_CONFLICT, "tool_name_taken"),
    AppToolNotFoundError: (status.HTTP_404_NOT_FOUND, "app_tool_not_found"),
    ToolNeedsChatError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "tool_needs_chat"),
    ToolNotAvailableError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "tool_not_available"),
    ToolAlreadyAttachedError: (status.HTTP_409_CONFLICT, "tool_already_attached"),
    ToolNotAttachedError: (status.HTTP_404_NOT_FOUND, "tool_not_attached"),
    AppToolLimitError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "app_tool_limit"),
    InvalidConditionError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_condition"),
    InvalidToolPolicyError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_tool_policy"),
    EndUserApprovalNeedsIdentityError: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "end_user_approval_needs_identity",
    ),
    UnknownSandboxProviderError: (status.HTTP_404_NOT_FOUND, "sandbox_provider_not_found"),
    InvalidSandboxSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_sandbox_settings"),
    McpServerNotFoundError: (status.HTTP_404_NOT_FOUND, "mcp_server_not_found"),
    McpServerExistsError: (status.HTTP_409_CONFLICT, "mcp_server_exists"),
    McpServerLimitError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "mcp_server_limit"),
    McpHandshakeError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "mcp_handshake_failed"),
    McpTooManyToolsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "mcp_too_many_tools"),
    McpToolChangedError: (status.HTTP_409_CONFLICT, "mcp_tool_changed"),
    McpNeedsAuthError: (status.HTTP_409_CONFLICT, "mcp_needs_auth"),
    InvalidMcpServerError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_mcp_server"),
    McpOAuthError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "oauth_failed"),
    McpOAuthDiscoveryError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "oauth_discovery_failed"),
    McpIssuerMismatchError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "oauth_issuer_mismatch"),
    McpClientIdNeededError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "oauth_client_id_needed"),
    McpSignInExpiredError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "sign_in_expired"),
    PublicUrlNotSetError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "public_url_not_set"),
    AppToolInvalidError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "app_tool_invalid"),
    AppNotFoundError: (status.HTTP_404_NOT_FOUND, "app_not_found"),
    WorkflowToolNotFoundError: (status.HTTP_404_NOT_FOUND, "workflow_tool_not_found"),
    WorkflowToolInvalidError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "workflow_tool_invalid"),
    WorkflowAlreadyToolError: (status.HTTP_409_CONFLICT, "workflow_already_tool"),
    WorkflowInUseError: (status.HTTP_409_CONFLICT, "workflow_in_use"),
    WorkflowNotFoundError: (status.HTTP_404_NOT_FOUND, "workflow_not_found"),
    VersionNotFoundError: (status.HTTP_404_NOT_FOUND, "workflow_version_not_found"),
    WorkflowNameTakenError: (status.HTTP_409_CONFLICT, "workflow_name_taken"),
    InvalidWorkflowNameError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_workflow_name"),
    TestProblemError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "test_problem"),
    DraftConflictError: (status.HTTP_409_CONFLICT, "draft_conflict"),
    InvalidGraphError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_graph"),
    InvalidWorkflowError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_workflow"),
    NotPublishedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "workflow_not_published"),
    RunNotFoundError: (status.HTTP_404_NOT_FOUND, "workflow_run_not_found"),
    RequestNotFoundError: (status.HTTP_404_NOT_FOUND, "workflow_request_not_found"),
    AlreadyDecidedError: (status.HTTP_409_CONFLICT, "already_decided"),
    InvalidAnswerError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_answer"),
    TooManyRunsError: (status.HTTP_429_TOO_MANY_REQUESTS, "too_many_runs"),
    WebhookNotFoundError: (status.HTTP_404_NOT_FOUND, "not_found"),
    WebhookBodyError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_body"),
    InvalidInputsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_inputs"),
    WorkflowOffError: (status.HTTP_409_CONFLICT, "workflow_off"),
    IdempotencyKeyReusedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "idempotency_key_reused"),
    PromptVersionNotFoundError: (status.HTTP_404_NOT_FOUND, "prompt_version_not_found"),
    AppInUseError: (status.HTTP_409_CONFLICT, "app_in_use"),
    AppNameTakenError: (status.HTTP_409_CONFLICT, "app_name_taken"),
    InvalidAppSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_app_settings"),
    EmptyPromptError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "empty_prompt"),
    PromptConflictError: (status.HTTP_409_CONFLICT, "prompt_conflict"),
    DeploymentNotFoundError: (status.HTTP_404_NOT_FOUND, "deployment_not_found"),
    SigningKeyNotFoundError: (status.HTTP_404_NOT_FOUND, "signing_key_not_found"),
    InvalidSigningKeyError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_signing_key"),
    SigningKeyConflictError: (status.HTTP_409_CONFLICT, "signing_key_conflict"),
    SigningKeyLimitReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "signing_key_limit_reached"),
    InvalidDeploymentKindError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_deployment_kind"),
    AdminToolsAttachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "admin_tools_attached"),
    ConsoleAdminsOnlyError: (status.HTTP_403_FORBIDDEN, "console_admins_only"),
    ConsoleReservedError: (status.HTTP_410_GONE, "console_reserved"),
    ProviderNotConfiguredError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "provider_not_configured"),
    AppHasAdminToolsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "admin_tools_attached"),
    InvalidRateLimitsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_rate_limits"),
    InvalidDeploymentSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_deployment_settings"),
    DeploymentLimitReachedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "deployment_limit_reached"),
    LimitAboveCeilingError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "limit_above_ceiling"),
    ChannelConnectionInUseError: (status.HTTP_409_CONFLICT, "channel_connection_in_use"),
    PublicHttpsRequiredError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "public_https_required"),
    ChannelConnectError: (status.HTTP_502_BAD_GATEWAY, "channel_connect_failed"),
    KnowledgeBaseNotFoundError: (status.HTTP_404_NOT_FOUND, "knowledge_base_not_found"),
    DocumentNotFoundError: (status.HTTP_404_NOT_FOUND, "document_not_found"),
    SegmentNotFoundError: (status.HTTP_404_NOT_FOUND, "segment_not_found"),
    KnowledgeBaseNameTakenError: (status.HTTP_409_CONFLICT, "knowledge_base_name_taken"),
    InvalidKnowledgeSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_knowledge_settings"),
    PropertyFieldInUseError: (status.HTTP_409_CONFLICT, "property_field_in_use"),
    PropertyFieldHasValuesError: (status.HTTP_409_CONFLICT, "property_field_has_values"),
    PropertyFieldsChangedError: (status.HTTP_409_CONFLICT, "property_fields_changed"),
    EmptyFileError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "empty_file"),
    FileTooLargeError: (status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large"),
    FileTypeNotAllowedError: (status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "file_type_not_allowed"),
    FileUnpacksTooLargeError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "file_unpacks_too_large"),
    FileContentMismatchError: (status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "file_content_mismatch"),
    InvalidUploadLimitsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_upload_limits"),
    ExternalKnowledgeBaseError: (status.HTTP_409_CONFLICT, "external_knowledge_base"),
    InvalidGraphSettingsError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_graph_settings"),
    PendingFileNotFoundError: (status.HTTP_404_NOT_FOUND, "pending_file_not_found"),
    PreviewBusyError: (status.HTTP_503_SERVICE_UNAVAILABLE, "preview_busy"),
    UnreadableFileError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "unreadable_file"),
    ExternalApiNotFoundError: (status.HTTP_404_NOT_FOUND, "external_api_not_found"),
    ExternalApiNameTakenError: (status.HTTP_409_CONFLICT, "external_api_name_taken"),
    InvalidExternalApiError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_external_api"),
    ExternalApiInUseError: (status.HTTP_409_CONFLICT, "external_api_in_use"),
    QuestionSetNotFoundError: (status.HTTP_404_NOT_FOUND, "question_set_not_found"),
    QuestionSetNameTakenError: (status.HTTP_409_CONFLICT, "question_set_name_taken"),
    QuestionNotFoundError: (status.HTTP_404_NOT_FOUND, "question_not_found"),
    QuestionSetFullError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "question_set_full"),
    QuestionSetEmptyError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "question_set_empty"),
    QuestionSetNotReadyError: (status.HTTP_409_CONFLICT, "question_set_not_ready"),
    QuestionSetGeneratingError: (status.HTTP_409_CONFLICT, "question_set_generating"),
    KnowledgeEmptyError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "knowledge_empty"),
    InvalidQuestionFileError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_question_file"),
    EvaluationNotFoundError: (status.HTTP_404_NOT_FOUND, "evaluation_not_found"),
    EvaluationAgentNotFoundError: (status.HTTP_404_NOT_FOUND, "app_not_found"),
    EvaluationAgentNotReadyError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "agent_not_ready"),
    InvalidEvaluationError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_evaluation"),
    MissingExpectedAnswersError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "missing_expected_answers"),
    TooManyEvaluationsError: (status.HTTP_429_TOO_MANY_REQUESTS, "too_many_evaluations"),
    EvaluationActiveError: (status.HTTP_409_CONFLICT, "evaluation_active"),
    ExternalCallError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "external_call_failed"),
}


def console_error_response(error: ConsoleError) -> JSONResponse:
    status_code, code = _STATUS_AND_CODE.get(type(error), (status.HTTP_400_BAD_REQUEST, "bad_request"))
    content: dict[str, object] = {"code": code, "message": error.message}
    if isinstance(error, InvalidQuestionFileError):
        content |= {"reason": error.reason, "row": error.row}
    if isinstance(error, InvalidEvaluationRequestError):
        status_code, content["code"] = status.HTTP_422_UNPROCESSABLE_CONTENT, error.code
    if isinstance(error, InvalidWorkflowError):
        content["problems"] = [{"code": p.code, "node": p.node, "setting": p.setting} for p in error.problems]
    if isinstance(error, TestProblemError):
        content["code"] = error.message
        if error.message in {"test_plan_stale", "request_conflict", "outcome_unknown"}:
            status_code = status.HTTP_409_CONFLICT
    if isinstance(error, InvalidGraphError):
        content["reason"] = error.reason
    if isinstance(error, ConnectionInUseError | AppInUseError | ManagedModelInUseError | WorkflowInUseError):
        content["used_by"] = [{"kind": u.kind, "id": str(u.id), "name": u.name} for u in error.used_by]
    if isinstance(error, PropertyFieldInUseError):
        content["field"] = error.field_name
        content["used_by"] = list(error.used_by)
    if isinstance(error, HttpCredentialInUseError):
        content["used_by"] = [{"kind": "workflow", "id": str(u.id), "name": u.name} for u in error.used_by]
    headers = {"Retry-After": str(error.retry_after_seconds)} if isinstance(error, TooManySignUpsError) else None
    return JSONResponse(status_code=status_code, content=content, headers=headers)


async def _handle_console_error(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, _CONSOLE_ERRORS):
        raise error
    return console_error_response(error)


def register_console_error_handlers(app: FastAPI) -> None:
    for error_type in _CONSOLE_ERRORS:
        app.add_exception_handler(error_type, _handle_console_error)
