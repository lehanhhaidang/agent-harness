"""Identity of one tool call (spec P3-07, items 1 and 9). Pure functions."""

import hashlib
import json
from collections.abc import Mapping
from typing import Any
from uuid import UUID

MAX_KEY_LENGTH = 200


def arguments_hash(arguments: Mapping[str, Any]) -> str:
    """SHA-256 of the arguments as canonical JSON: the order of keys does not matter."""
    content = json.dumps(arguments, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(content.encode()).hexdigest()


def idempotency_key(run_id: UUID, call_id: str) -> str:
    """`<run_id>:<call_id>`: the same for a call that is made again after a pause or a crash.

    A provider's very long call id is replaced by its hash, so the key always fits a header and a column.
    """
    key = f"{run_id}:{call_id}"
    if len(key) <= MAX_KEY_LENGTH and key.isascii() and key.isprintable():
        return key
    return f"{run_id}:{hashlib.sha256(call_id.encode()).hexdigest()}"
