"""Celery entry point.

Start a worker with:
    uv run celery -A celery_app worker --loglevel INFO
(On Windows, run workers in Docker; Celery does not support Windows.)
"""

from configs import DawkeepSettings
from extensions.celery_setup import build_celery
from extensions.logging_setup import configure_logging

settings = DawkeepSettings()
configure_logging(settings.LOG_LEVEL)
celery = build_celery(settings)
