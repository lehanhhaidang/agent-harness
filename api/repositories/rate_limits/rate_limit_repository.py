"""SQL implementation of `RateLimitSource`."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from enums.chat import MessageStatus
from libs.caller import DeploymentId, WorkspaceId
from models import Deployment, Message
from repositories.deployments.deployment_repository import rate_limit_values
from services.deployments.contracts import RateLimitValues

ACTIVE_STATUSES = (MessageStatus.PENDING, MessageStatus.RUNNING)


class SqlRateLimitSource:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def deployment_limits(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> RateLimitValues:
        statement = select(Deployment.rate_limits).where(
            Deployment.workspace_id == workspace_id, Deployment.id == deployment_id
        )
        with self._sessions() as session:
            saved = session.scalar(statement)
            return rate_limit_values(saved or {})

    def count_active_runs(self, workspace_id: WorkspaceId, deployment_id: DeploymentId, started_after: datetime) -> int:
        statement = select(func.count()).where(
            Message.workspace_id == workspace_id,
            Message.deployment_id == deployment_id,
            Message.status.in_(ACTIVE_STATUSES),
            Message.created_at > started_after,
        )
        with self._sessions() as session:
            return int(session.scalar(statement) or 0)
