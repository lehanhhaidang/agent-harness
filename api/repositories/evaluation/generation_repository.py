"""SQL implementation of `QuestionGenerationStore`. Every statement filters by `workspace_id`.

`evaluation_datasets.generation` holds the plan and how far it is. It is only written under a lock on the set.
"""

from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.evaluation import QuestionKind, QuestionSetStatus
from libs.caller import AppId, WorkspaceId
from libs.clock import utcnow
from models import EvaluationDataset, EvaluationDatasetRow
from repositories.evaluation.question_set_repository import SqlQuestionSetStore
from repositories.evaluation.room import check_room
from services.evaluation.contracts import ModelChoice
from services.evaluation.generation_contracts import GenerationJob, NewGeneration, PlannedQuestion, Tried
from services.evaluation.run_contracts import (
    QuestionSet,
    QuestionSetId,
    QuestionSetNameTakenError,
    QuestionSetNotFoundError,
)
from services.knowledge.contracts import SegmentId


class SqlQuestionGenerationStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory
        self._sets = SqlQuestionSetStore(session_factory)

    def create(self, workspace_id: WorkspaceId, name: str, new: NewGeneration, *, max_active: int) -> QuestionSet:
        try:
            with self._sessions.begin() as session:
                check_room(session, workspace_id, max_active)
                row = EvaluationDataset(
                    workspace_id=workspace_id,
                    name=name,
                    status=QuestionSetStatus.GENERATING,
                    generation={
                        "app_id": str(new.app_id),
                        "provider": new.model.provider,
                        "model": new.model.model,
                        "wanted": new.wanted,
                        "plan": [[str(item.segment_id), item.kind.value] for item in new.plan],
                        "next": 0,
                        "made": 0,
                        "skipped": 0,
                        "requests": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "error_code": None,
                    },
                )
                session.add(row)
                session.flush()
                set_id = QuestionSetId(row.id)
        except IntegrityError as error:
            raise QuestionSetNameTakenError from error
        return self._sets.get(workspace_id, set_id)

    def job(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> GenerationJob | None:
        with self._sessions() as session:
            row = _load(session, workspace_id, set_id)
            if row is None or row.generation is None or row.status is not QuestionSetStatus.GENERATING:
                return None
            data = row.generation
            questions = session.scalars(select(EvaluationDatasetRow.question).where(*_rows(workspace_id, set_id)))
            return GenerationJob(
                app_id=AppId(UUID(data["app_id"])),
                model=ModelChoice(data["provider"], data["model"]),
                missing=data["wanted"] - data["made"],
                next=data["next"],
                plan=tuple(
                    PlannedQuestion(SegmentId(UUID(segment_id)), QuestionKind(kind))
                    for segment_id, kind in data["plan"][data["next"] :]
                ),
                questions=tuple(questions),
            )

    def save(self, workspace_id: WorkspaceId, set_id: QuestionSetId, tried: Tried) -> None:
        with self._sessions.begin() as session:
            row = _load(session, workspace_id, set_id, lock=True)
            if row is None or row.generation is None:
                return
            data = dict(row.generation)
            data["requests"] += tried.usage.requests
            data["input_tokens"] += tried.usage.input_tokens
            data["output_tokens"] += tried.usage.output_tokens
            if row.status is QuestionSetStatus.GENERATING:
                data["next"] += tried.tries
                data["made"] += len(tried.questions)
                data["skipped"] += tried.tries - len(tried.questions)
                last = session.scalar(
                    select(func.coalesce(func.max(EvaluationDatasetRow.position), 0)).where(
                        *_rows(workspace_id, set_id)
                    )
                )
                session.add_all(
                    EvaluationDatasetRow(
                        workspace_id=workspace_id,
                        dataset_id=set_id,
                        position=position,
                        question=item.question.question,
                        expected_answer=item.question.expected_answer,
                        source={
                            "kind": item.source.kind.value,
                            "document_name": item.source.document_name,
                            "passage": item.source.passage,
                        },
                    )
                    for position, item in enumerate(tried.questions, start=(last or 0) + 1)
                )
            row.generation, row.updated_at = data, utcnow()

    def finish(self, workspace_id: WorkspaceId, set_id: QuestionSetId, error_code: str | None = None) -> None:
        with self._sessions.begin() as session:
            row = _load(session, workspace_id, set_id, lock=True)
            if row is None or row.generation is None or row.status is not QuestionSetStatus.GENERATING:
                return
            made = session.scalar(
                select(func.count()).select_from(EvaluationDatasetRow).where(*_rows(workspace_id, set_id))
            )
            row.status = QuestionSetStatus.REVIEW if made else QuestionSetStatus.FAILED
            row.generation, row.updated_at = {**row.generation, "error_code": error_code}, utcnow()

    def accept(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        with self._sessions.begin() as session:
            row = _load(session, workspace_id, set_id, lock=True)
            if row is None:
                raise QuestionSetNotFoundError
            if row.status is QuestionSetStatus.REVIEW:
                row.status, row.updated_at = QuestionSetStatus.READY, utcnow()


def _load(
    session: Session, workspace_id: WorkspaceId, set_id: QuestionSetId, *, lock: bool = False
) -> EvaluationDataset | None:
    statement = select(EvaluationDataset).where(
        EvaluationDataset.workspace_id == workspace_id, EvaluationDataset.id == set_id
    )
    return session.scalar(statement.with_for_update() if lock else statement)


def _rows(workspace_id: WorkspaceId, set_id: QuestionSetId) -> tuple[ColumnElement[bool], ...]:
    return (EvaluationDatasetRow.workspace_id == workspace_id, EvaluationDatasetRow.dataset_id == set_id)
