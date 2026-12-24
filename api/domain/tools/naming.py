"""Tool names the model APIs accept (pure functions).

Sources: OpenAI limits function names to `[a-zA-Z0-9_-]` and 64 characters; prefixing a source's
tools with a short identifier is the common way to avoid collisions (LangChain `{server}_{tool}`,
`server__tool` adapters, Pydantic AI `PrefixTools`, Claude Code `mcp__<server>__<tool>`).

Invariants: `identifier_from` never contains `__`, so `<identifier>__<tool>` names from different
sources cannot collide through the separator; `model_safe_name` maps distinct inputs to distinct
outputs with overwhelming probability, because a cut name keeps a hash of the original.
"""

import hashlib
import re
import unicodedata

MAX_TOOL_NAME = 64
MAX_IDENTIFIER = 24
HASH_CHARS = 6
SEPARATOR = "__"
RESERVED_IDENTIFIERS = frozenset({"http", "app", "mcp", "workflow"})
"""Prefixes of HTTP tools, apps, and workflows as tools, and one kept free for MCP."""

_UNSAFE = re.compile(r"[^a-zA-Z0-9_-]")


def identifier_from(name: str) -> str:
    """A short identifier from a display name: `[a-z0-9_]`, single underscores, at most 24 characters.

    Accents are dropped first (`Hỏi đáp` → `hoi_dap`). A name with no Latin letters or digits left (Chinese,
    Japanese) becomes `t_` and 6 characters of its hash, so different names stay different.
    """
    plain = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")
    slug = re.sub(r"_+", "_", slug)[:MAX_IDENTIFIER].strip("_")
    return slug or f"t_{hashlib.sha256(name.encode()).hexdigest()[:HASH_CHARS]}"


def model_safe_name(name: str) -> str:
    """`name` with unsafe characters replaced by `_`, cut to 64 characters with a hash suffix when longer."""
    safe = _UNSAFE.sub("_", name)
    if len(safe) <= MAX_TOOL_NAME:
        return safe
    digest = hashlib.sha256(name.encode()).hexdigest()[:HASH_CHARS]
    return f"{safe[: MAX_TOOL_NAME - HASH_CHARS - 1]}_{digest}"


def prefixed(identifier: str, tool: str) -> str:
    return model_safe_name(f"{identifier}{SEPARATOR}{tool}")
