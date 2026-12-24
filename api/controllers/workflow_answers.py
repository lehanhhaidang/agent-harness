"""Public page that answers what a workflow asked by mail. The signed token in the address is the only key."""

import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, status
from pydantic import BaseModel, Field

from extensions.dependencies import ServicesDep
from services.workflows.request_contracts import RequestNotFoundError

router = APIRouter(prefix="/workflow-answers", tags=["workflow answers"])
ROBOTS = re.compile(r"bot\b|crawl|spider|slurp|scan|preview|headless|fetch|monitor", re.IGNORECASE)
"""Programs that open the links of a mail. They must not decide for the person."""


class WorkflowQuestionResponse(BaseModel):
    answer_type: Literal["approval", "text", "form"]
    title: str
    text: str
    submit_label: str | None
    form: dict[str, Any] | None = Field(description="The form's fields, as a JSON Schema object.")
    css: str | None


class WorkflowAnswerSubmission(BaseModel):
    approved: bool | None = Field(default=None, description="For an approval: the button that was pressed.")
    values: dict[str, Any] = Field(default_factory=dict, description="`text`, or the values of the form.")


@router.get("/{token}", response_model=WorkflowQuestionResponse)
def get_workflow_question(token: str, services: ServicesDep) -> WorkflowQuestionResponse:
    """What the page asks. `404` for a link that does not work (any more), `409` once it was answered."""
    question = services.workflow_answers.question(token)
    shown = question.details
    return WorkflowQuestionResponse(
        answer_type=shown["answer_type"],
        title=shown.get("title") or "",
        text=shown.get("text") or question.message,
        submit_label=shown.get("submit_label"),
        form=shown.get("form"),
        css=shown.get("css"),
    )


@router.post("/{token}", status_code=status.HTTP_204_NO_CONTENT)
def answer_workflow_question(
    token: str, body: WorkflowAnswerSubmission, services: ServicesDep, user_agent: Annotated[str, Header()] = ""
) -> None:
    """Answer once; the run goes on. `404` and `409` as for reading, `422` for an answer that does not fit."""
    if not user_agent or ROBOTS.search(user_agent):
        raise RequestNotFoundError
    services.workflow_answers.answer(token, body.approved, body.values)
