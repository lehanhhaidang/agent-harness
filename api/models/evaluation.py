"""Question sets and evaluations of agents (spec P7-02)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from enums.evaluation import AnswerStatus, EvaluationStatus, QuestionSetStatus
from models.base import IdMixin, TimestampMixin, TypeBase
from models.column_lengths import CODE_LENGTH, MODEL_LENGTH, NAME_LENGTH
from models.types import EnumText, JSONColumn, LongText, StringUUID


class EvaluationDataset(IdMixin, TimestampMixin, TypeBase):
    """A named list of questions, called a question set in the Admin UI."""

    __tablename__ = "evaluation_datasets"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    status: Mapped[QuestionSetStatus] = mapped_column(
        EnumText(QuestionSetStatus), default=QuestionSetStatus.READY, server_default="ready"
    )
    generation: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, default=None)
    """How its questions are generated from documents, and how far that is (spec P7-05a); None for other sets."""


class EvaluationDatasetRow(IdMixin, TimestampMixin, TypeBase):
    """`position` starts at 1."""

    __tablename__ = "evaluation_dataset_rows"
    __table_args__ = (UniqueConstraint("dataset_id", "position"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    dataset_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("evaluation_datasets.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(LongText)
    expected_answer: Mapped[str | None] = mapped_column(LongText, default=None)
    criterion: Mapped[str | None] = mapped_column(LongText, default=None)
    """What the answer to this question has to meet (spec P7-10)."""
    source: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, default=None)
    """The kind and the passage a generated question comes from; None for others. The passage is a copy."""


class EvaluationRun(IdMixin, TimestampMixin, TypeBase):
    """One evaluation. It keeps copies of the names, prompts, and models it started with, so it stays readable after
    the question set or the agent changed or was deleted."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (Index("ix_evaluation_runs_workspace_created", "workspace_id", "created_at"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    dataset_id: Mapped[UUID | None] = mapped_column(
        StringUUID, ForeignKey("evaluation_datasets.id", ondelete="SET NULL")
    )
    dataset_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    app_id: Mapped[UUID | None] = mapped_column(StringUUID, ForeignKey("apps.id", ondelete="SET NULL"))
    app_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    variants: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn)
    """One or two `{prompt, provider, model}`."""
    metrics: Mapped[list[str]] = mapped_column(JSONColumn)
    judge_provider: Mapped[str | None] = mapped_column(String(CODE_LENGTH))
    judge_model: Mapped[str | None] = mapped_column(String(MODEL_LENGTH))
    embedding_provider: Mapped[str | None] = mapped_column(String(CODE_LENGTH))
    embedding_model: Mapped[str | None] = mapped_column(String(MODEL_LENGTH))
    use_tools: Mapped[bool] = mapped_column(Boolean)
    criteria: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list, server_default=text("'[]'"))
    """Checked on every answer; an answer's verdicts point here by index."""
    status: Mapped[EvaluationStatus] = mapped_column(EnumText(EvaluationStatus), default=EvaluationStatus.PENDING)
    error_code: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    judge_requests: Mapped[int] = mapped_column(Integer, default=0)
    judge_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    judge_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class EvaluationAnswer(IdMixin, TimestampMixin, TypeBase):
    """The answer of one variant to one question, with its scores."""

    __tablename__ = "evaluation_answers"
    __table_args__ = (UniqueConstraint("run_id", "position", "variant"),)

    workspace_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("workspaces.id", ondelete="CASCADE"))
    run_id: Mapped[UUID] = mapped_column(StringUUID, ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    variant: Mapped[int] = mapped_column(Integer)
    """Index into the evaluation's `variants`."""
    question: Mapped[str] = mapped_column(LongText)
    expected_answer: Mapped[str | None] = mapped_column(LongText)
    criterion: Mapped[str | None] = mapped_column(LongText, default=None)
    """The question's own, copied when the evaluation started."""
    status: Mapped[AnswerStatus] = mapped_column(EnumText(AnswerStatus), default=AnswerStatus.PENDING)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    """Workers that took it since it was last pending on purpose."""
    answer: Mapped[str] = mapped_column(LongText, default="")
    contexts: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    tools: Mapped[list[str]] = mapped_column(JSONColumn, default_factory=list)
    scores: Mapped[dict[str, float]] = mapped_column(JSONColumn, default_factory=dict)
    problems: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, default_factory=list)
    verdicts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONColumn, default_factory=list, server_default=text("'[]'")
    )
    """`{criterion, passed, reason, problem}`; `criterion` is None for the question's own."""
    error_code: Mapped[str | None] = mapped_column(String(CODE_LENGTH), default=None)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
