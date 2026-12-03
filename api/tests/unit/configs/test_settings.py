import pytest
from pydantic import SecretStr, ValidationError

from configs import HarnessSettings


def test_database_uri_encodes_credentials(settings: HarnessSettings) -> None:
    custom = settings.model_copy(update={"DB_USERNAME": "user@x", "DB_PASSWORD": SecretStr("p:ss/word")})

    assert custom.SQLALCHEMY_DATABASE_URI == "postgresql+psycopg://user%40x:p%3Ass%2Fword@localhost:5432/harness"


def test_redis_url_omits_auth_without_password(settings: HarnessSettings) -> None:
    assert settings.REDIS_URL == "redis://localhost:6379/0"


def test_redis_url_includes_password_when_set(settings: HarnessSettings) -> None:
    custom = settings.model_copy(update={"REDIS_PASSWORD": SecretStr("pw")})

    assert custom.REDIS_URL == "redis://:pw@localhost:6379/0"


def test_secret_key_must_be_long_enough() -> None:
    with pytest.raises(ValidationError):
        HarnessSettings(BESO_SECRET_KEY="short", _env_file=None)


def test_empty_secret_key_means_generated() -> None:
    assert HarnessSettings(BESO_SECRET_KEY="", _env_file=None).BESO_SECRET_KEY is None


def test_secret_key_is_not_exposed_in_repr(settings: HarnessSettings) -> None:
    assert settings.BESO_SECRET_KEY is not None
    assert settings.BESO_SECRET_KEY.get_secret_value() not in repr(settings)


def test_the_old_secret_key_name_is_still_read(monkeypatch: pytest.MonkeyPatch) -> None:
    old = "old-name-secret-key-that-is-long-enough"
    monkeypatch.setenv("HARNESS_SECRET_KEY", old)
    monkeypatch.setenv("HARNESS_SECRET_KEY_FILE", "old/secret_key")

    settings = HarnessSettings(_env_file=None)

    assert settings.BESO_SECRET_KEY is not None
    assert settings.BESO_SECRET_KEY.get_secret_value() == old
    assert settings.BESO_SECRET_KEY_FILE == "old/secret_key"


def test_the_new_secret_key_name_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_SECRET_KEY", "old-name-secret-key-that-is-long-enough")
    monkeypatch.setenv("BESO_SECRET_KEY", "new-name-secret-key-that-is-long-enough")

    settings = HarnessSettings(_env_file=None)

    assert settings.BESO_SECRET_KEY is not None
    assert settings.BESO_SECRET_KEY.get_secret_value() == "new-name-secret-key-that-is-long-enough"
