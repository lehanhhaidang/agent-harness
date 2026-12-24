"""How many evaluations a workspace may run at once, the generation of question sets included."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from enums.evaluation import ACTIVE_EVALUATIONS, QuestionSetStatus
from libs.caller import WorkspaceId
from models import EvaluationDataset, EvaluationRun, Workspace
from services.evaluation.run_contracts import TooManyEvaluationsError


def check_room(session: Session, workspace_id: WorkspaceId, max_active: int) -> None:
    """Under a lock on the workspace, so two started at once are both counted. Raises `TooManyEvaluationsError`."""
    session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    running = select(func.count()).select_from(EvaluationRun)
    generating = select(func.count()).select_from(EvaluationDataset)
    active = [
        session.scalar(
            running.where(EvaluationRun.workspace_id == workspace_id, EvaluationRun.status.in_(ACTIVE_EVALUATIONS))
        ),
        session.scalar(
            generating.where(
                EvaluationDataset.workspace_id == workspace_id,
                EvaluationDataset.status == QuestionSetStatus.GENERATING,
            )
        ),
    ]
    if sum(number or 0 for number in active) >= max_active:
        raise TooManyEvaluationsError
