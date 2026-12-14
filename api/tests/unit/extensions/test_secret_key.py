"""The master key: configured, or generated once and kept in a file."""

import stat
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from configs import HarnessSettings
from extensions.secret_key import SecretKeyUnavailableError, resolve_secret_key

CONFIGURED = "c" * 40


def settings(key_file: Path, key: str | None = None) -> HarnessSettings:
    return HarnessSettings(
        HARNESS_SECRET_KEY=SecretStr(key) if key else None,
        HARNESS_SECRET_KEY_FILE=str(key_file),
        _env_file=None,
    )


def test_configured_key_wins_and_no_file_is_written(tmp_path: Path) -> None:
    key_file = tmp_path / "secret_key"

    assert resolve_secret_key(settings(key_file, CONFIGURED)) == CONFIGURED
    assert not key_file.exists()


def test_generated_key_is_kept_and_reused(tmp_path: Path) -> None:
    key_file = tmp_path / "storage" / "secret_key"

    first = resolve_secret_key(settings(key_file))
    second = resolve_secret_key(settings(key_file))

    assert first == second
    assert len(first) >= 32
    assert key_file.read_text(encoding="utf-8").strip() == first
    assert list(key_file.parent.iterdir()) == [key_file]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_generated_key_file_is_private(tmp_path: Path) -> None:
    key_file = tmp_path / "secret_key"
    resolve_secret_key(settings(key_file))

    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600


def test_a_damaged_key_file_is_refused(tmp_path: Path) -> None:
    key_file = tmp_path / "secret_key"
    key_file.write_text("\n", encoding="utf-8")

    with pytest.raises(SecretKeyUnavailableError):
        resolve_secret_key(settings(key_file))


def test_an_unwritable_location_is_reported(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("", encoding="utf-8")

    with pytest.raises(SecretKeyUnavailableError):
        resolve_secret_key(settings(blocker / "secret_key"))
