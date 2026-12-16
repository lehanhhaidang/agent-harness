"""Workflow ceilings (spec P4-05, item 14). Values are suggested defaults; the operator may lower or raise them."""

from pydantic import Field
from pydantic_settings import BaseSettings


class WorkflowSettings(BaseSettings):
    WORKFLOW_MAX_NODES: int = Field(default=50, gt=1, le=500, description="Most nodes one workflow may have.")
