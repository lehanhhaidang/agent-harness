"""Periodic work of the approvals slice, sent by the `beat` service every minute (spec P3-07, item 7)."""

import logging

from celery import shared_task

from adapters.queue.names import TASK_APPROVALS_EXPIRE
from extensions.celery_setup import task_services
from tasks.base import DawkeepTask

logger = logging.getLogger(__name__)


@shared_task(base=DawkeepTask, name=TASK_APPROVALS_EXPIRE)
def expire_approvals() -> int:
    """Apply timeouts and queue the runs that can continue. Idempotent: a decided request is left alone."""
    runs = task_services().approvals.expire_due()
    if runs:
        logger.info("queued %d paused runs: %s", len(runs), ", ".join(str(run) for run in runs))
    return len(runs)
