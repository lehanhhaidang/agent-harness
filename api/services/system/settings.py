"""Installation settings kept in the database."""

import logging
from dataclasses import dataclass

from pydantic import ValidationError

from libs.caller import AdminCaller
from services.system.contracts import SignUpSettings, SystemSettingStore

logger = logging.getLogger(__name__)

SIGN_UP = "sign_up"


@dataclass(frozen=True, slots=True)
class SystemSettingsService:
    """Read on every use, never cached: the API and the workers must act on a change at once."""

    store: SystemSettingStore

    def sign_up(self) -> SignUpSettings:
        value = self.store.read(SIGN_UP)
        try:
            return SignUpSettings.model_validate(value or {})
        except ValidationError:
            # Fail closed: the defaults keep sign-up off.
            logger.exception("The saved sign-up settings are not valid; using the defaults.")
            return SignUpSettings()

    def save_sign_up(self, caller: AdminCaller, settings: SignUpSettings) -> SignUpSettings:
        self.store.write(SIGN_UP, settings.model_dump(), caller.account_id)
        return settings
