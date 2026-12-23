"""Evaluation settings (specs P7-01, P7-02). Values are suggested defaults."""

from pydantic import Field
from pydantic_settings import BaseSettings


class EvaluationSettings(BaseSettings):
    EVALUATION_MAX_CONCURRENCY: int = Field(
        default=8, gt=0, le=64, description="Most judge or embedding metric calls in flight for one scoring call."
    )
    EVALUATION_METRIC_TIMEOUT_SECONDS: int = Field(
        default=120, gt=0, description="A single metric call on a single row is cut after this long."
    )
    EVALUATION_PARALLEL_ROWS: int = Field(
        default=4, gt=0, le=32, description="Answers one evaluation asks for at the same time."
    )
