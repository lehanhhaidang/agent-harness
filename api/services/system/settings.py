"""Installation settings kept in the database."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from libs.caller import AdminCaller
from services.system.contracts import SignUpSettings, SystemLimits, SystemSettingStore

logger = logging.getLogger(__name__)

SIGN_UP = "sign_up"
LIMITS = "limits"


def parse_limits(value: Mapping[str, Any] | None) -> SystemLimits:
    try:
        return SystemLimits.model_validate(value or {})
    except ValidationError:
        logger.exception("The saved limits are not valid; using the defaults.")
        return SystemLimits()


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

    def limits(self) -> SystemLimits:
        return parse_limits(self.store.read(LIMITS))

    def save_limits(self, caller: AdminCaller, limits: SystemLimits) -> SystemLimits:
        """Lower limits remove nothing: they stop additions, and clip values workspaces saved before."""
        self.store.write(LIMITS, limits.model_dump(), caller.account_id)
        return limits
