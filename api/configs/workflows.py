"""Workflow ceilings (spec P4-05, item 14). Values are suggested defaults; the operator may lower or raise them."""

from pydantic import Field, NonNegativeInt
from pydantic_settings import BaseSettings


class WorkflowSettings(BaseSettings):
    WORKFLOW_PACKAGE_MAX_BYTES: int = Field(default=5 * 1024 * 1024, gt=0)
    WORKFLOW_MAX_NODES: int = Field(default=50, gt=1, le=500, description="Most nodes one workflow may have.")
    WORKFLOW_MAX_FOR_EACH_ITEMS: int = Field(default=50, gt=0, description="Most items one For-each may run.")
    WORKFLOW_RUN_MAX_SECONDS: int = Field(
        default=1800, gt=0, description="Running time of one run, without time spent waiting for people."
    )
    WORKFLOW_MAX_QUEUED_RUNS: int = Field(default=10, gt=0, description="Runs of one workflow that may wait to start.")
    WORKFLOW_RETRY_SECONDS: int = Field(default=10, ge=0, description="Pause before a failed step tries again.")
    WORKFLOW_TEST_REUSE_RUNS: int = Field(
        default=20, ge=0, description="An admin's last draft tests whose results a new test may use again."
    )
    WORKFLOW_RETRY_MAX_SECONDS: int = Field(
        default=300, ge=0, description="Longest pause between attempts; the pause doubles with each one."
    )
    WORKFLOW_SEND_RETRY_SECONDS: tuple[NonNegativeInt, ...] = Field(
        default=(10, 60, 300), description="Pauses before each new attempt to send a message that may pass later."
    )
    WORKFLOW_REQUEUE_SECONDS: int = Field(
        default=300, ge=60, description="A run still waiting to start after this long is sent to the queue again."
    )
    WORKFLOW_MIN_SCHEDULE_MINUTES: int = Field(default=5, gt=0, description="Shortest time between scheduled runs.")
    WORKFLOW_RUN_RETENTION_DAYS: int = Field(default=30, gt=0, description="Runs are deleted this long after they end.")
    WORKFLOW_WEBHOOK_CALLS_PER_MINUTE: int = Field(default=30, gt=0, description="Webhook calls one workflow accepts.")
