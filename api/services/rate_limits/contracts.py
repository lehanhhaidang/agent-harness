"""Ports of the rate limits slice."""

from datetime import datetime
from typing import Protocol

from libs.caller import DeploymentId, WorkspaceId
from services.deployments.contracts import RateLimitValues


class RateLimitSource(Protocol):
    def deployment_limits(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> RateLimitValues:
        """The deployment's saved limits; all defaults when it is missing."""
        ...

    def count_active_runs(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, started_after: datetime) -> int:
        """Runs of the deployment still `pending` or `running` that started after `started_after`."""
        ...
