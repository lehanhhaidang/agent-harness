"""ASGI application factory.

Run in development with:
    uv run uvicorn app:create_app --factory --reload
"""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.routing import APIRoute

from configs import DawkeepSettings
from controllers.approval_errors import register_approval_error_handlers
from controllers.body_limits import DEFAULT_BODY_BYTES, tool_import_body_bytes, workflow_body_bytes
from controllers.channel_hooks import router as channel_hooks_router
from controllers.console.api_keys import router as console_api_keys_router
from controllers.console.app_tools import router as console_app_tools_router
from controllers.console.approvals import router as console_approvals_router
from controllers.console.apps import router as console_apps_router
from controllers.console.auth import router as console_auth_router
from controllers.console.code_sandbox import router as console_code_sandbox_router
from controllers.console.connections import router as console_connections_router
from controllers.console.conversations import router as console_conversations_router
from controllers.console.deployments import router as console_deployments_router
from controllers.console.embeddings import router as console_embeddings_router
from controllers.console.errors import register_console_error_handlers
from controllers.console.evaluation import router as console_evaluation_router
from controllers.console.external_knowledge import router as console_external_knowledge_router
from controllers.console.http_credentials import router as console_http_credentials_router
from controllers.console.knowledge import router as console_knowledge_router
from controllers.console.knowledge_files import router as console_knowledge_files_router
from controllers.console.knowledge_graph import router as console_knowledge_graph_router
from controllers.console.mcp_servers import public_router as mcp_public_router
from controllers.console.mcp_servers import router as console_mcp_servers_router
from controllers.console.members import router as console_members_router
from controllers.console.providers import router as console_providers_router
from controllers.console.quotas import router as console_quotas_router
from controllers.console.retrieval import router as console_retrieval_router
from controllers.console.setup import router as console_setup_router
from controllers.console.setup_agent import hide_setup_agent
from controllers.console.setup_agent import router as console_setup_agent_router
from controllers.console.system import router as console_system_router
from controllers.console.system_models import router as console_system_models_router
from controllers.console.tool_imports import router as console_tool_imports_router
from controllers.console.tool_policies import router as console_tool_policies_router
from controllers.console.tools import router as console_tools_router
from controllers.console.workflow_bots import router as console_workflow_bots_router
from controllers.console.workflow_resources import router as workflow_resources_router
from controllers.console.workflow_resources import services_router as workflow_services_router
from controllers.console.workflow_tests import router as workflow_tests_router
from controllers.console.workflow_tools import router as console_workflow_tools_router
from controllers.console.workflows import requests_router as console_workflow_requests_router
from controllers.console.workflows import router as console_workflows_router
from controllers.health import router as health_router
from controllers.v1.chat import router as v1_chat_router
from controllers.v1.errors import register_api_error_handlers
from controllers.v1.mcp import build_mcp_sessions
from controllers.v1.mcp import router as v1_mcp_router
from controllers.v1.workflows import router as v1_workflows_router
from controllers.widget.chat import router as widget_chat_router
from controllers.widget.errors import register_widget_error_handlers
from controllers.widget.session import router as widget_session_router
from controllers.workflow_answers import router as workflow_answers_router
from controllers.workflow_forms import router as workflow_forms_router
from controllers.workflow_hooks import router as workflow_hooks_router
from extensions.application_services import ApplicationServices, build_application_services
from extensions.logging_setup import configure_logging

logger = logging.getLogger(__name__)


def install_setup_agents(services: ApplicationServices) -> None:
    """Bring every workspace's Setup Agent to this release (spec P4-03). A failure is logged, not fatal: the API
    still serves, and the next start tries again."""
    try:
        services.setup_agent.ensure_all()
    except Exception:
        logger.exception("The Setup Agent could not be installed")


def operation_id(route: APIRoute) -> str:
    """OpenAPI operation ids are the handler names, so the generated web client reads naturally.

    Invariant: handler names are unique across the API (checked by a test).
    """
    return route.name


def larger_bodies(settings: DawkeepSettings) -> list[tuple[APIRouter, int]]:
    """Routers whose requests may pass the default limit. Routes that take a file state their own."""
    workflow = workflow_body_bytes(settings.WORKFLOW_MAX_PAYLOAD_MB)
    return [
        (console_workflows_router, workflow),
        (workflow_tests_router, workflow),
        (workflow_resources_router, workflow),
        (workflow_hooks_router, workflow),
        (v1_workflows_router, workflow),
        (v1_mcp_router, workflow),
        (console_tool_imports_router, tool_import_body_bytes(settings.TOOL_IMPORT_MAX_DOCUMENT_BYTES)),
    ]


def create_app(settings: DawkeepSettings | None = None) -> FastAPI:
    """Build the API. `settings` defaults to values read from the environment."""
    resolved = settings if settings is not None else DawkeepSettings()
    configure_logging(resolved.LOG_LEVEL)
    services = build_application_services(resolved)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        await run_in_threadpool(install_setup_agents, services)
        # The MCP side can be opened only once, so each start of the app gets its own.
        app.state.mcp_sessions = build_mcp_sessions(resolved.APP_NAME, resolved.APP_VERSION)
        async with app.state.mcp_sessions.run():
            yield
        await services.resources.aclose()

    app = FastAPI(
        title=resolved.APP_NAME,
        version=resolved.APP_VERSION,
        lifespan=lifespan,
        generate_unique_id_function=operation_id,
        max_body_size=DEFAULT_BODY_BYTES,
    )
    app.state.services = services
    register_console_error_handlers(app)
    register_approval_error_handlers(app)
    register_widget_error_handlers(app)
    register_api_error_handlers(app)
    routers = (
        health_router,
        console_setup_router,
        console_auth_router,
        console_members_router,
        console_system_router,
        console_system_models_router,
        console_quotas_router,
        console_providers_router,
        console_connections_router,
        console_http_credentials_router,
        console_tools_router,
        console_tool_imports_router,
        console_app_tools_router,
        console_workflow_tools_router,
        console_mcp_servers_router,
        console_code_sandbox_router,
        mcp_public_router,
        console_apps_router,
        console_conversations_router,
        console_tool_policies_router,
        console_approvals_router,
        console_deployments_router,
        console_api_keys_router,
        console_knowledge_router,
        console_knowledge_files_router,
        console_knowledge_graph_router,
        console_evaluation_router,
        console_external_knowledge_router,
        console_retrieval_router,
        console_embeddings_router,
        console_setup_agent_router,
        console_workflows_router,
        console_workflow_bots_router,
        workflow_tests_router,
        workflow_resources_router,
        workflow_services_router,
        console_workflow_requests_router,
        workflow_answers_router,
        workflow_forms_router,
        workflow_hooks_router,
        channel_hooks_router,
        widget_session_router,
        widget_chat_router,
        v1_chat_router,
        v1_workflows_router,
        v1_mcp_router,
    )
    hidden = [Depends(hide_setup_agent)]
    larger = larger_bodies(resolved)
    for router in routers:
        app.include_router(
            router,
            dependencies=hidden if router.prefix.startswith("/console/api") else None,
            max_body_size=next((size for known, size in larger if known is router), None),
        )
    return app
