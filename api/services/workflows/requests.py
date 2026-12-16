"""Owners and admins answer what workflows ask (spec P4-05, item 9; P4-06, item 8)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from domain.inputs.forms import InputProblemError, check_choice, check_values
from libs.caller import AdminCaller
from services.workflows.request_contracts import InvalidAnswerError, OpenRequest, RequestInbox


@dataclass(frozen=True, slots=True)
class WorkflowRequestService:
    inbox: RequestInbox
    continue_after: Callable[[UUID], None]
    """Queue the run whose node waits on a request."""
    clock: Callable[[], datetime]

    def open(self, caller: AdminCaller) -> list[OpenRequest]:
        return self.inbox.open(caller.workspace_id)

    def answer(
        self, caller: AdminCaller, request_id: UUID, accept: bool, content: Mapping[str, Any] | None = None
    ) -> None:
        """Accept (with the answer a question needs) or decline. Raises `RequestNotFoundError`,
        `AlreadyDecidedError`, or `InvalidAnswerError`."""
        request = self.inbox.get(caller.workspace_id, request_id)
        answer = _checked(request, content) if accept else None
        status = "answered" if accept else "declined"
        self.inbox.decide(caller.workspace_id, request_id, status, answer, f"account:{caller.account_id}")
        self.continue_after(request_id)

    def expire_due(self) -> int:
        """Called every minute by `beat`: a request nobody decided in time ends, and its run goes on."""
        expired = self.inbox.expire_due(self.clock())
        for request_id in expired:
            self.continue_after(request_id)
        return len(expired)


def _checked(request: OpenRequest, content: Mapping[str, Any] | None) -> dict[str, Any] | None:
    try:
        if request.kind == "choose":
            options = [str(option["id"]) for option in request.details.get("options", [])]
            return check_choice(content, options, multiple=False)
        if request.kind == "form":
            return check_values(request.details.get("fields", {}), content)
    except InputProblemError as error:
        raise InvalidAnswerError(str(error)) from error
    if content:
        raise InvalidAnswerError("Only a choice or a form takes an answer.")
    return None
