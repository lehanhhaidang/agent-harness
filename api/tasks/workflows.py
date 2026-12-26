"""Workflow run task (spec P4-05, item 11). Idempotent: the use case holds the run's lock and continues after the
last stored node, so a redelivered task repeats nothing that finished."""

import logging
from uuid import UUID

from celery import Task, shared_task

from adapters.queue.names import TASK_WORKFLOW_ADVANCE, TASK_WORKFLOW_TICK
from extensions.celery_setup import task_services
from services.workflows.run_contracts import WorkflowRunId
from tasks.base import DawkeepTask

logger = logging.getLogger(__name__)

BUSY_RETRY_SECONDS = 30
BUSY_MAX_RETRIES = 80


@shared_task(base=DawkeepTask, bind=True, name=TASK_WORKFLOW_ADVANCE, max_retries=BUSY_MAX_RETRIES)
def advance_workflow(self: Task, run_id: str) -> None:
    services = task_services()
    run = WorkflowRunId(UUID(run_id))
    try:
        moved = services.workflow_runs.advance(run)
    except Exception:
        # Adapter boundary: any unexpected failure still ends the run.
        logger.exception("workflow run %s failed unexpectedly", run_id)
        services.workflow_runs.fail_unexpectedly(run)
        raise
    if not moved:
        raise self.retry(countdown=BUSY_RETRY_SECONDS)


@shared_task(base=DawkeepTask, name=TASK_WORKFLOW_TICK)
def tick_workflows() -> int:
    """Sent by `beat` every minute: requests nobody decided in time end and their runs go on, due schedules start
    runs, and runs past the retention time are deleted."""
    services = task_services()
    expired = services.workflow_requests.expire_due()
    started = services.workflow_runs.fire_schedules()
    forgotten = services.workflow_runs.forget_old_runs()
    purged = services.workflow_resources.purge_expired()
    if purged:
        logger.info("workflows: %d expired files deleted", purged)
    if expired or started or forgotten:
        logger.info(
            "workflows: %d requests expired, %d scheduled runs, %d old runs deleted", expired, started, forgotten
        )
    return started
