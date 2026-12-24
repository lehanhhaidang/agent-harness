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
_NAME = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


@dataclass(frozen=True, slots=True)
class Report:
    """Where to report, and the admin's texts; an empty `text` lists the outputs."""

    conversation_id: UUID
    text: str = ""
    failed_text: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"conversation_id": str(self.conversation_id), "text": self.text, "failed_text": self.failed_text}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(UUID(str(data["conversation_id"])), str(data.get("text", "")), str(data.get("failed_text", "")))

    def written(self, *, succeeded: bool, outputs: Mapping[str, Any]) -> str:
        if not succeeded:
            return self.failed_text.strip() or DEFAULT_FAILED_TEXT
        if self.text.strip():
            text = _NAME.sub(lambda found: _shown(outputs.get(found[1], "")), self.text)
        else:
            text = "\n".join(f"{name}: {_shown(value)}" for name, value in outputs.items())
        return text.strip()[:MAX_REPORT_CHARS] or DONE_TEXT


def _shown(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
