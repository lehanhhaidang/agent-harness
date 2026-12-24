"""SQL implementation of `QuestionSetStore`. Every statement filters by `workspace_id`."""

from collections.abc import Sequence
from itertools import starmap

from sqlalchemy import Select, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.evaluation import QuestionKind, QuestionSetStatus
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import EvaluationDataset, EvaluationDatasetRow
from services.evaluation.contracts import JudgeUsage
from services.evaluation.run_contracts import (
    GenerationProgress,
    Question,
    QuestionId,
    QuestionNotFoundError,
    QuestionSet,
    QuestionSetFullError,
    QuestionSetGeneratingError,
    QuestionSetId,
    QuestionSetNameTakenError,
    QuestionSetNotFoundError,
    QuestionSource,
    StoredQuestion,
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

    def questions(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> list[StoredQuestion]:
        statement = (
            select(EvaluationDatasetRow)
            .where(EvaluationDatasetRow.workspace_id == workspace_id, EvaluationDatasetRow.dataset_id == set_id)
            .order_by(EvaluationDatasetRow.position)
        )
        with self._sessions() as session:
            return [_question(row) for row in session.scalars(statement)]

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
                        criterion=item.criterion,
                    )
                    for position, item in enumerate(questions, start=1)
                )
                set_id = QuestionSetId(row.id)
        except IntegrityError as error:
            raise QuestionSetNameTakenError from error
        return self.get(workspace_id, set_id)

    def rename(self, workspace_id: WorkspaceId, set_id: QuestionSetId, name: str) -> QuestionSet:
        try:
            with self._sessions.begin() as session:
                session.execute(
                    update(EvaluationDataset)
                    .where(EvaluationDataset.workspace_id == workspace_id, EvaluationDataset.id == set_id)
                    .values(name=name, updated_at=utcnow())
                )
        except IntegrityError as error:
            raise QuestionSetNameTakenError from error
        return self.get(workspace_id, set_id)

    def add_question(
        self, workspace_id: WorkspaceId, set_id: QuestionSetId, question: Question, *, max_questions: int
    ) -> StoredQuestion:
        """Under a lock on the set, so two questions added at once get different positions and are both counted."""
        with self._sessions.begin() as session:
            target = _editable(session, workspace_id, set_id)
            if target.status is QuestionSetStatus.FAILED:
                target.status = QuestionSetStatus.REVIEW  # It has a question now, so an admin can accept it.
            count, last = session.execute(
                select(func.count(), func.coalesce(func.max(EvaluationDatasetRow.position), 0)).where(
                    EvaluationDatasetRow.workspace_id == workspace_id, EvaluationDatasetRow.dataset_id == set_id
                )
            ).one()
            if count >= max_questions:
                raise QuestionSetFullError(max_questions)
            row = EvaluationDatasetRow(
                workspace_id=workspace_id,
                dataset_id=set_id,
                position=last + 1,
                question=question.question,
                expected_answer=question.expected_answer,
                criterion=question.criterion,
            )
            session.add(row)
            session.flush()
            return _question(row)

    def replace_question(
        self, workspace_id: WorkspaceId, set_id: QuestionSetId, question_id: QuestionId, question: Question
    ) -> StoredQuestion:
        with self._sessions.begin() as session:
            row = session.scalar(
                select(EvaluationDatasetRow)
                .where(
                    EvaluationDatasetRow.workspace_id == workspace_id,
                    EvaluationDatasetRow.dataset_id == set_id,
                    EvaluationDatasetRow.id == question_id,
                )
                .with_for_update()
            )
            if row is None:
                raise QuestionNotFoundError
            row.question, row.expected_answer = question.question, question.expected_answer
            row.criterion = question.criterion
            row.updated_at = utcnow()
            return _question(row)

    def remove_question(self, workspace_id: WorkspaceId, set_id: QuestionSetId, question_id: QuestionId) -> None:
        with self._sessions.begin() as session:
            removed = session.execute(
                delete(EvaluationDatasetRow)
                .where(
                    EvaluationDatasetRow.workspace_id == workspace_id,
                    EvaluationDatasetRow.dataset_id == set_id,
                    EvaluationDatasetRow.id == question_id,
                )
                .returning(EvaluationDatasetRow.id)
            ).scalar_one_or_none()
        if removed is None:
            raise QuestionNotFoundError

    def delete(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        with self._sessions.begin() as session:
            session.delete(_editable(session, workspace_id, set_id))


def _editable(session: Session, workspace_id: WorkspaceId, set_id: QuestionSetId) -> EvaluationDataset:
    """The locked set. Raises `QuestionSetNotFoundError`, or `QuestionSetGeneratingError` while a worker adds to it."""
    row = session.scalar(
        select(EvaluationDataset)
        .where(EvaluationDataset.workspace_id == workspace_id, EvaluationDataset.id == set_id)
        .with_for_update()
    )
    if row is None:
        raise QuestionSetNotFoundError
    if row.status is QuestionSetStatus.GENERATING:
        raise QuestionSetGeneratingError
    return row


def _counted(workspace_id: WorkspaceId) -> Select[EvaluationDataset, int, int, int]:
    """Each set with its number of questions, and how many have an expected answer and a criterion."""
    return (
        select(
            EvaluationDataset,
            func.count(EvaluationDatasetRow.id),
            func.count(EvaluationDatasetRow.expected_answer),
            func.count(EvaluationDatasetRow.criterion),
        )
        .outerjoin(EvaluationDatasetRow, EvaluationDatasetRow.dataset_id == EvaluationDataset.id)
        .where(EvaluationDataset.workspace_id == workspace_id)
        .group_by(EvaluationDataset.id)
    )


def _question(row: EvaluationDatasetRow) -> StoredQuestion:
    data = row.source
    source = QuestionSource(QuestionKind(data["kind"]), data["document_name"], data["passage"]) if data else None
    return StoredQuestion(QuestionId(row.id), row.question, row.expected_answer, source, row.criterion)


def _record(row: EvaluationDataset, questions: int, with_expected_answer: int, with_criterion: int) -> QuestionSet:
    data = row.generation
    generation = None
    if data is not None:
        usage = JudgeUsage(data["requests"], data["input_tokens"], data["output_tokens"])
        generation = GenerationProgress(data["wanted"], data["made"], data["skipped"], usage, data["error_code"])
    return QuestionSet(
        id=QuestionSetId(row.id),
        name=row.name,
        questions=questions,
        with_expected_answer=with_expected_answer,
        created_at=row.created_at,
        status=row.status,
        generation=generation,
        with_criterion=with_criterion,
    )
