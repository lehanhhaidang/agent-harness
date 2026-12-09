"""Pinning MCP tool definitions (spec P3-03, items 2, 3, and 5). Pure functions.

An approved tool is identified by the hash of everything the model reads about it. A server that
changes any of it after approval (a "rug pull") no longer matches, so the tool is blocked until an
admin approves it again. Annotations are hints and are not part of the hash.
"""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

HASHED_FIELDS = ("name", "title", "description", "inputSchema", "outputSchema")


def definition_hash(definition: Mapping[str, Any]) -> str:
    """SHA-256 of the hashed fields in canonical JSON: sorted keys, no whitespace. A missing field counts as null."""
    pinned = {field: definition.get(field) for field in HASHED_FIELDS}
    canonical = json.dumps(pinned, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()
