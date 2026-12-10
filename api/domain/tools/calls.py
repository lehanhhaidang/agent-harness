"""Identity of one tool call (spec P3-07, items 1 and 9). Pure functions."""

import hashlib
import json
from collections.abc import Mapping
from typing import Any
from uuid import UUID

MAX_KEY_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 200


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


def argument_descriptions(schema: Mapping[str, Any], depth: int = 3) -> dict[str, str]:
    """What each argument means, by dotted path (`body.amount`), for the person who approves a call.

    Only what the schema says directly; an argument without a description is shown by its own name.
    """
    found: dict[str, str] = {}
    properties = schema.get("properties")
    for name, node in properties.items() if isinstance(properties, Mapping) else ():
        if not isinstance(node, Mapping):
            continue
        text = node.get("description") or node.get("title")
        if isinstance(text, str) and text.strip():
            found[name] = text.strip()[:MAX_DESCRIPTION_LENGTH]
        if depth > 1:
            nested = argument_descriptions(node, depth - 1)
            found.update({f"{name}.{path}": description for path, description in nested.items()})
    return found
