"""The public page where someone answers what a workflow asked by mail (spec W11-08)."""

import hashlib
import hmac
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from domain.inputs.forms import MAX_STRING_VALUE, InputProblemError, check_values
from enums.workflows import WorkflowRequestStatus
from libs.caller import WorkspaceId
from services.workflows.request_contracts import AlreadyDecidedError, InvalidAnswerError, RequestNotFoundError

SIGNATURE_BYTES = 16


@dataclass(frozen=True, slots=True)
class MailQuestion:
    workspace_id: WorkspaceId
    message: str
    details: Mapping[str, Any]
    """`answer_type` with what its page shows."""
    status: str


class MailQuestionStore(Protocol):
    def mail_question(self, request_id: UUID) -> MailQuestion | None:
        """None also once its run has ended, or its workspace is locked."""
        ...

    def decide(
        self, workspace_id: WorkspaceId, request_id: UUID, status: str, answer: Mapping[str, Any] | None, by: str
    ) -> None:
        """Raises `AlreadyDecidedError`."""
        ...


@dataclass(frozen=True, slots=True)
class PublicAnswers:
    store: MailQuestionStore
    key: bytes
    public_url: str | None
    continue_after: Callable[[UUID], None]
    clock: Callable[[], datetime]

    def link(self, request_id: UUID) -> str | None:
        """The page of a question; None without a public address."""
        base = (self.public_url or "").rstrip("/")
        return f"{base}/a/{self._token(request_id)}" if base else None

    def question(self, token: str) -> MailQuestion:
        """Raises `RequestNotFoundError`, or `AlreadyDecidedError` once it is answered."""
        return self._open(token)[1]

    def answer(self, token: str, approved: bool | None, content: Mapping[str, Any]) -> None:
        """Raises as `question`, or `InvalidAnswerError`."""
        request_id, question = self._open(token)
        given = {**_checked(question.details, approved, content), "answered_at": self.clock().isoformat()}
        self.store.decide(question.workspace_id, request_id, WorkflowRequestStatus.ANSWERED, given, "mail")
        self.continue_after(request_id)

    def _open(self, token: str) -> tuple[UUID, MailQuestion]:
        request_id = self._request(token)
        question = self.store.mail_question(request_id) if request_id else None
        if request_id is None or question is None:
            raise RequestNotFoundError
        if question.status == WorkflowRequestStatus.ANSWERED:
            raise AlreadyDecidedError
        if question.status != WorkflowRequestStatus.PENDING:
            raise RequestNotFoundError
        return request_id, question

    def _token(self, request_id: UUID) -> str:
        return urlsafe_b64encode(request_id.bytes + self._signature(request_id.bytes)).decode().rstrip("=")

    def _signature(self, data: bytes) -> bytes:
        return hmac.digest(self.key, data, hashlib.sha256)[:SIGNATURE_BYTES]

    def _request(self, token: str) -> UUID | None:
        try:
            raw = urlsafe_b64decode(token.encode("ascii") + b"=" * (-len(token) % 4))
        except ValueError:
            return None
        if len(raw) != 16 + SIGNATURE_BYTES or not hmac.compare_digest(raw[16:], self._signature(raw[:16])):
            return None
        return UUID(bytes=raw[:16])


def _checked(details: Mapping[str, Any], approved: bool | None, content: Mapping[str, Any]) -> dict[str, Any]:
    kind = details["answer_type"]
    if kind == "approval":
        if approved is None or (not approved and details.get("approval") != "double"):
            raise InvalidAnswerError("Choose one of the buttons.")
        return {"approved": approved}
    if kind == "text":
        text = content.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_STRING_VALUE:
            raise InvalidAnswerError(f"The answer takes 1 to {MAX_STRING_VALUE} characters.")
        return {"text": text}
    try:
        return {"form": check_values(details["form"], content)}
    except InputProblemError as error:
        raise InvalidAnswerError(str(error)) from error
