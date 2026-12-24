"""What a background run says to the conversation it was started from (spec W10-03b). No model writes it."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Self
from uuid import UUID

MAX_REPORT_CHARS = 20_000
DONE_TEXT = "The job is done."
"""For a run without outputs."""
DEFAULT_FAILED_TEXT = "The job did not finish."
CHAT_FAILED_TEXT = "Something went wrong. Try again."
_NAME = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


@dataclass(frozen=True, slots=True)
class Report:
    """Where to report, and the admin's texts; an empty `text` lists the outputs."""

    conversation_id: UUID
    text: str = ""
    failed_text: str = ""
    chat_run_id: UUID | None = None
    """The message this run answers (spec W10-10); None when the report is a message of its own."""
    asked: bool = False
    """That message was already answered, with a question (spec W10-12): what comes now needs another way."""

    def to_dict(self) -> dict[str, str]:
        kept = {"conversation_id": str(self.conversation_id), "text": self.text, "failed_text": self.failed_text}
        if self.chat_run_id:
            kept["chat_run_id"] = str(self.chat_run_id)
        return kept | ({"asked": "yes"} if self.asked else {})

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        answers = data.get("chat_run_id")
        return cls(
            UUID(str(data["conversation_id"])),
            str(data.get("text", "")),
            str(data.get("failed_text", "")),
            UUID(str(answers)) if answers else None,
            "asked" in data,
        )

    def written(self, *, succeeded: bool, outputs: Mapping[str, Any]) -> str:
        if not succeeded:
            return self.failed_text.strip() or DEFAULT_FAILED_TEXT
        if self.text.strip():
            text = _NAME.sub(lambda found: _shown(outputs.get(found[1], "")), self.text)
        else:
            text = _listed(outputs)
        return text.strip()[:MAX_REPORT_CHARS] or DONE_TEXT

    def answer(self, *, succeeded: bool, outputs: Mapping[str, Any]) -> str:
        """What the person who wrote reads: the only output as it is, several by name, and nothing without any."""
        if not succeeded:
            return self.failed_text.strip() or CHAT_FAILED_TEXT
        text = _shown(next(iter(outputs.values()))) if len(outputs) == 1 else _listed(outputs)
        return text.strip()[:MAX_REPORT_CHARS]


def _listed(outputs: Mapping[str, Any]) -> str:
    return "\n".join(f"{name}: {_shown(value)}" for name, value in outputs.items())


def _shown(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
