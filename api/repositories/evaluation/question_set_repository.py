"""SQL implementation of `QuestionSetStore`. Every statement filters by `workspace_id`."""

from collections.abc import Sequence
from itertools import starmap

from sqlalchemy import Select, delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from models import EvaluationDataset, EvaluationDatasetRow
from services.evaluation.run_contracts import (
    Question,
    QuestionSet,
    QuestionSetId,
    QuestionSetNameTakenError,
    QuestionSetNotFoundError,
)


class SqlQuestionSetStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def all(self, workspace_id: WorkspaceId) -> list[QuestionSet]:
        statement = _counted(workspace_id).order_by(EvaluationDataset.created_at.desc(), EvaluationDataset.id)
        with self._sessions() as session:
            return list(starmap(_record, session.execute(statement)))

    def get(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> QuestionSet:
        with self._sessions() as session:
            row = session.execute(_counted(workspace_id).where(EvaluationDataset.id == set_id)).one_or_none()
        if row is None:
            raise QuestionSetNotFoundError
        return _record(*row)

    def questions(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> list[Question]:
        statement = (
            select(EvaluationDatasetRow.question, EvaluationDatasetRow.expected_answer)
            .where(EvaluationDatasetRow.workspace_id == workspace_id, EvaluationDatasetRow.dataset_id == set_id)
            .order_by(EvaluationDatasetRow.position)
        )
        with self._sessions() as session:
            return list(starmap(Question, session.execute(statement)))

    def create(self, workspace_id: WorkspaceId, name: str, questions: Sequence[Question]) -> QuestionSet:
        try:
            with self._sessions.begin() as session:
                row = EvaluationDataset(workspace_id=workspace_id, name=name)
                session.add(row)
                session.flush()
                session.add_all(
                    EvaluationDatasetRow(
                        workspace_id=workspace_id,
                        dataset_id=row.id,
                        position=position,
                        question=item.question,
                        expected_answer=item.expected_answer,
                    )
                    for position, item in enumerate(questions, start=1)
                )
                set_id = QuestionSetId(row.id)
        except IntegrityError as error:
            raise QuestionSetNameTakenError from error
        return self.get(workspace_id, set_id)

    def delete(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        with self._sessions.begin() as session:
            deleted = session.execute(
                delete(EvaluationDataset)
                .where(EvaluationDataset.workspace_id == workspace_id, EvaluationDataset.id == set_id)
                .returning(EvaluationDataset.id)
            ).scalar_one_or_none()
        if deleted is None:
            raise QuestionSetNotFoundError


def _counted(workspace_id: WorkspaceId) -> Select[EvaluationDataset, int, int]:
    """Each set with its number of questions, and how many have an expected answer."""
    return (
        select(
            EvaluationDataset,
            func.count(EvaluationDatasetRow.id),
            func.count(EvaluationDatasetRow.expected_answer),
        )
        .outerjoin(EvaluationDatasetRow, EvaluationDatasetRow.dataset_id == EvaluationDataset.id)
        .where(EvaluationDataset.workspace_id == workspace_id)
        .group_by(EvaluationDataset.id)
    )


def _record(row: EvaluationDataset, questions: int, with_expected_answer: int) -> QuestionSet:
    return QuestionSet(QuestionSetId(row.id), row.name, questions, with_expected_answer, row.created_at)
