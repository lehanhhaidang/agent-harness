"""Give an account a new password, for someone who cannot sign in, such as the owner.

Run where the API runs: `docker compose exec api python -m scripts.reset_password owner@example.com`.
"""

import argparse
import sys
from getpass import getpass

from pydantic import TypeAdapter, ValidationError

from adapters.auth.passwords import Argon2PasswordHasher
from adapters.auth.redis_stores import RedisLoginLimiter
from configs import DawkeepSettings
from controllers.console.passwords import NewPassword
from extensions.database import build_engine, build_session_factory
from extensions.redis_setup import build_redis
from repositories.accounts.account_repository import SqlAccountStore
from services.accounts.contracts import MemberNotFoundError
from services.accounts.password_reset import PasswordResetService

RULE = "The password needs 8 to 128 characters, with an upper-case letter, a lower-case letter, and a digit."


def reset_password(settings: DawkeepSettings, email: str, password: str) -> None:
    """Raises `MemberNotFoundError` for an unknown email, and `ValidationError` for a password that breaks the rule."""
    checked = TypeAdapter(NewPassword).validate_python(password)
    engine = build_engine(settings.SQLALCHEMY_DATABASE_URI)
    redis = build_redis(settings.REDIS_URL)
    try:
        PasswordResetService(
            accounts=SqlAccountStore(build_session_factory(engine)),
            hasher=Argon2PasswordHasher(),
            limiter=RedisLoginLimiter(redis, settings.LOGIN_MAX_FAILURES, settings.LOGIN_LOCKOUT_SECONDS),
        ).by_operator(email, checked)
    finally:
        redis.close()
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Give an account a new password.")
    parser.add_argument("email")
    email = parser.parse_args().email
    password = getpass("New password: ")
    if getpass("New password again: ") != password:
        sys.exit("The passwords do not match. Nothing was changed.")
    try:
        reset_password(DawkeepSettings(), email, password)
    except ValidationError:
        # Not shown as it is: the message of a `ValidationError` contains the password.
        sys.exit(f"{RULE} Nothing was changed.")
    except MemberNotFoundError:
        sys.exit(f"No account has the email {email}. Nothing was changed.")
    sys.stdout.write(f"The password of {email} was changed. Every device was signed out.\n")


if __name__ == "__main__":
    main()
