"""ASGI application factory.

Run in development with:
    uv run uvicorn app:create_app --factory --reload
"""

from fastapi import FastAPI

from configs import HarnessSettings
from controllers.health import router as health_router
from extensions.application_services import build_application_services
from extensions.logging_setup import configure_logging


def create_app(settings: HarnessSettings | None = None) -> FastAPI:
    """Build the API. `settings` defaults to values read from the environment."""
    resolved = settings if settings is not None else HarnessSettings()
    configure_logging(resolved.LOG_LEVEL)

    app = FastAPI(title=resolved.APP_NAME, version=resolved.APP_VERSION)
    app.state.services = build_application_services(resolved)
    app.include_router(health_router)
    return app
