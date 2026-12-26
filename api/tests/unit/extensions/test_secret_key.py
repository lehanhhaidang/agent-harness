"""The master key: configured, or generated once and kept in a file."""

import stat
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from configs import DawkeepSettings
from extensions.secret_key import SecretKeyUnavailableError, resolve_secret_key

CONFIGURED = "c" * 40


def settings(key_file: Path, key: str | None = None) -> DawkeepSettings:
    return DawkeepSettings(
        DAWKEEP_SECRET_KEY=SecretStr(key) if key else None,
        DAWKEEP_SECRET_KEY_FILE=str(key_file),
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


@pytest.mark.parametrize(
    ("old", "value", "new"),
    [
        ("HARNESS_SECRET_KEY", CONFIGURED, "DAWKEEP_SECRET_KEY"),
        ("HARNESS_SECRET_KEY_FILE", "storage/key", "DAWKEEP_SECRET_KEY_FILE"),
    ],
)
def test_only_an_old_name_refuses_to_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old: str, value: str, new: str
) -> None:
    """Rename to Dawkeep (spec P6-16): starting with another key would make saved credentials unreadable."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DAWKEEP_SECRET_KEY", raising=False)
    monkeypatch.delenv("DAWKEEP_SECRET_KEY_FILE", raising=False)
    monkeypatch.setenv(old, value)

    with pytest.raises(SecretKeyUnavailableError, match=f"{old} is now called {new}") as refused:
        resolve_secret_key(DawkeepSettings(_env_file=None))

    assert value not in str(refused.value)
    assert list(tmp_path.iterdir()) == []


def test_an_old_name_next_to_the_new_one_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_SECRET_KEY", "o" * 40)

    assert resolve_secret_key(settings(tmp_path / "secret_key", CONFIGURED)) == CONFIGURED


def test_an_empty_old_name_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_SECRET_KEY", "")

    assert len(resolve_secret_key(settings(tmp_path / "secret_key"))) >= 32
