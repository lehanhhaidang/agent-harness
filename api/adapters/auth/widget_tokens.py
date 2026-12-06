"""Short-lived chat session tokens (HS256, key derived from the master key for this purpose only).

The widget keeps the token in memory and sends it as a bearer token; it never
holds the host's signing key or the host token after admission.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import jwt

from libs.caller import (
    AnonymousCaller,
    AppId,
    ChatCaller,
    DeploymentId,
    EndUserCaller,
    EndUserId,
    RoleId,
    WorkspaceId,
)
from services.widget.contracts import InvalidWidgetTokenError

ALGORITHM = "HS256"
ISSUER = "agent-harness"
TOKEN_TYPE = "widget"
KIND_USER = "user"
KIND_ANONYMOUS = "anonymous"
REQUIRED_CLAIMS = ["exp", "iat", "iss", "sub", "wid", "app", "dep", "typ", "kind", "roles", "rids"]


class JwtWidgetTokenCodec:
    def __init__(self, key: bytes, ttl_seconds: int, clock: Callable[[], datetime]) -> None:
        self._key = key
        self._ttl = timedelta(seconds=ttl_seconds)
        self._clock = clock

    def issue(self, caller: ChatCaller) -> str:
        now = self._clock()
        payload: dict[str, Any] = {
            "iss": ISSUER,
            "typ": TOKEN_TYPE,
            "sub": str(caller.end_user_id),
            "wid": str(caller.workspace_id),
            "app": str(caller.app_id),
            "dep": str(caller.deployment_id),
            "iat": now,
            "exp": now + self._ttl,
            "rids": [str(role_id) for role_id in caller.role_ids],
        }
        if isinstance(caller, EndUserCaller):
            payload |= {"kind": KIND_USER, "roles": list(caller.roles), "attrs": dict(caller.attributes)}
        else:
            payload |= {"kind": KIND_ANONYMOUS, "roles": [caller.role]}
        return jwt.encode(payload, self._key, algorithm=ALGORITHM)

    def decode(self, token: str) -> ChatCaller:
        try:
            payload = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                options={"require": REQUIRED_CLAIMS},
            )
            return _caller(payload)
        except (jwt.PyJWTError, ValueError, KeyError, TypeError) as error:
            raise InvalidWidgetTokenError from error


def _caller(payload: dict[str, Any]) -> ChatCaller:
    if payload["typ"] != TOKEN_TYPE:
        raise ValueError("not a widget token")
    workspace_id = WorkspaceId(UUID(payload["wid"]))
    app_id = AppId(UUID(payload["app"]))
    deployment_id = DeploymentId(UUID(payload["dep"]))
    end_user_id = EndUserId(UUID(payload["sub"]))
    roles = tuple(str(role) for role in payload["roles"])
    role_ids = tuple(RoleId(UUID(str(role_id))) for role_id in payload["rids"])
    if not roles or len(role_ids) != len(roles):
        raise ValueError("token has no role or mismatched role IDs")
    if payload["kind"] == KIND_ANONYMOUS:
        return AnonymousCaller(
            workspace_id=workspace_id,
            app_id=app_id,
            deployment_id=deployment_id,
            end_user_id=end_user_id,
            role=roles[0],
            role_id=role_ids[0],
        )
    attributes = {str(k): str(v) for k, v in dict(payload.get("attrs", {})).items()}
    return EndUserCaller(
        workspace_id=workspace_id,
        app_id=app_id,
        deployment_id=deployment_id,
        end_user_id=end_user_id,
        roles=roles,
        role_ids=role_ids,
        attributes=attributes,
    )
