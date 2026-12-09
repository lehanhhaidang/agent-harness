"""The shared key callers must send. `SANDBOX_API_KEY` when set; otherwise one generated into `SANDBOX_KEY_FILE`,
a file the API and worker read through a shared volume."""

import os
import secrets
from pathlib import Path

DEFAULT_KEY_FILE = "storage/sandbox/key"


def service_key() -> str:
    """Raises `OSError` when no key is given and the file cannot be written."""
    given = os.environ.get("SANDBOX_API_KEY", "").strip()
    if given:
        return given
    path = Path(os.environ.get("SANDBOX_KEY_FILE") or DEFAULT_KEY_FILE)
    if path.exists():
        stored = path.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(32)
    partial = path.with_suffix(".new")
    partial.write_text(key, encoding="utf-8")
    partial.replace(path)
    return key
