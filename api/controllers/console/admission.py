"""Admission for the Admin API: the access cookie must be valid, and unsafe methods need a CSRF token.

The CSRF check is double-submit: the `X-CSRF-Token` header must equal the CSRF
cookie, and the token's signature must be bound to the signed-in account.
"""

import hmac
from typing import Annotated

from fastapi import Depends, Request

from controllers.console.cookies import ACCESS_COOKIE, CSRF_COOKIE, CSRF_HEADER, read_cookie
from extensions.dependencies import ServicesDep
from libs.caller import AdminCaller
from services.accounts.contracts import ForbiddenError, InvalidSessionError

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def admit_admin(request: Request, services: ServicesDep) -> AdminCaller:
    """Raises `InvalidSessionError` without a valid session, `ForbiddenError` on a failed CSRF check."""
    token = read_cookie(request, ACCESS_COOKIE, services.console)
    if not token:
        raise InvalidSessionError
    caller = services.sessions.admit(token)
    if request.method not in SAFE_METHODS:
        _check_csrf(request, services, caller)
    return caller


def _check_csrf(request: Request, services: ServicesDep, caller: AdminCaller) -> None:
    header = request.headers.get(CSRF_HEADER, "")
    cookie = read_cookie(request, CSRF_COOKIE, services.console) or ""
    if not header or not hmac.compare_digest(header, cookie) or not services.csrf.verify(header, caller.account_id):
        raise ForbiddenError


AdminDep = Annotated[AdminCaller, Depends(admit_admin)]
