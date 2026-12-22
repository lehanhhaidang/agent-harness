"""SQL implementation of `SummaryStore`."""

from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from libs.clock import utcnow
from models import ConversationSummary
from services.chat.contracts import RunId, RunRecord, StoredSummary


class SqlSummaryStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get(self, run: RunRecord) -> StoredSummary | None:
        statement = select(ConversationSummary).where(
            ConversationSummary.workspace_id == run.owner.workspace_id,
            ConversationSummary.conversation_id == run.conversation_id,
        )
        with self._sessions() as session:
            row = session.scalar(statement)
            if row is None:
                return None
            return StoredSummary(
                text=row.summary,
                covered_until=RunId(row.covered_until),
                input_tokens=row.input_tokens,
                output_tokens=row.output_tokens,
            )

    def save(self, run: RunRecord, summary: StoredSummary, replaces: RunId | None) -> bool:
        values = {
            "summary": summary.text,
            "covered_until": summary.covered_until,
            "input_tokens": summary.input_tokens,
            "output_tokens": summary.output_tokens,
        }
        keys = {"workspace_id": run.owner.workspace_id, "conversation_id": run.conversation_id}
        try:
            with self._sessions.begin() as session:
                if replaces is None:
                    session.add(ConversationSummary(**keys, **values))
                    return True
                statement = (
                    update(ConversationSummary)
                    .where(
                        ConversationSummary.workspace_id == run.owner.workspace_id,
                        ConversationSummary.conversation_id == run.conversation_id,
                        ConversationSummary.covered_until == replaces,
                    )
                    .values(**values, updated_at=utcnow())
                )
                return cast(CursorResult[Any], session.execute(statement)).rowcount == 1
        except IntegrityError:
            # Another worker wrote the first summary, or the conversation was deleted.
            return False
