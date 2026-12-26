"""Resolve the master key: the configured one, or a generated key kept in a file.

With DAWKEEP_SECRET_KEY empty, the first process to start generates a random
key and links it into place atomically; every later start, and every other
process sharing the file, reads that key back. Losing the file makes stored
provider credentials unreadable, so it is backed up with the database.
"""

import os
import secrets
from pathlib import Path

from configs import DawkeepSettings
from configs.security import MIN_SECRET_KEY_LENGTH

KEY_BYTES = 48
OWNER_ONLY = 0o600


class SecretKeyUnavailableError(RuntimeError):
    """No key is configured and none can be read from or written to the key file."""


def resolve_secret_key(settings: DawkeepSettings) -> str:
    if settings.DAWKEEP_SECRET_KEY is not None:
        return settings.DAWKEEP_SECRET_KEY.get_secret_value()
    _refuse_old_names(settings)
    return _load_or_create(Path(settings.DAWKEEP_SECRET_KEY_FILE))


def _refuse_old_names(settings: DawkeepSettings) -> None:
    """An install from before the rename would otherwise start with another key and lose its credentials."""
    if settings.HARNESS_SECRET_KEY is not None:
        old = "HARNESS_SECRET_KEY"
    elif settings.HARNESS_SECRET_KEY_FILE is not None and "DAWKEEP_SECRET_KEY_FILE" not in settings.model_fields_set:
        old = "HARNESS_SECRET_KEY_FILE"
    else:
        return
    new = old.replace("HARNESS", "DAWKEEP")
    raise SecretKeyUnavailableError(f"{old} is now called {new}. Rename it in your .env and keep the same value.")


def _load_or_create(path: Path) -> str:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            return _create(path)
        except FileExistsError:
            return _load(path)
    except OSError as error:
        raise SecretKeyUnavailableError(
            f"DAWKEEP_SECRET_KEY is not set and {path} cannot be read or created. "
            "Set DAWKEEP_SECRET_KEY or make the key file's directory writable."
        ) from error


def _create(path: Path) -> str:
    """Write the key to a private temporary file, then link it into place.

    The link fails with `FileExistsError` when another process won the race, and
    no process ever sees a half-written key file.
    """
    key = secrets.token_urlsafe(KEY_BYTES)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, OWNER_ONLY)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(key)
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return key


def _load(path: Path) -> str:
    key = path.read_text(encoding="utf-8").strip()
    if len(key) < MIN_SECRET_KEY_LENGTH:
        raise SecretKeyUnavailableError(f"The key in {path} is empty or too short; restore it from a backup.")
    return key
