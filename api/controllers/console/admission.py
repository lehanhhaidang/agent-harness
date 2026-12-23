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
from services.system.contracts import SystemAreaHiddenError

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def admit_account(request: Request, services: ServicesDep) -> AdminCaller:
    """Any signed-in account of the workspace, `member` included (spec P2-07).

    Raises `InvalidSessionError` without a valid session, `ForbiddenError` on a failed CSRF check.
    Only sign-out, the caller's own account, their chat pages, and private standalone sessions use it.
    """
    token = read_cookie(request, ACCESS_COOKIE, services.console)
    if not token:
        raise InvalidSessionError
    caller = services.sessions.admit(token)
    if request.method not in SAFE_METHODS:
        _check_csrf(request, services, caller)
    return caller


def admit_admin(request: Request, services: ServicesDep) -> AdminCaller:
    """An owner or admin. Raises as `admit_account`, and `ForbiddenError` for a `member`."""
    caller = admit_account(request, services)
    if not caller.administers:
        raise ForbiddenError
    return caller


def admit_system_admin(caller: Annotated[AdminCaller, Depends(admit_admin)]) -> AdminCaller:
    """Raises as `admit_admin`, and `SystemAreaHiddenError` for everyone but the system admin."""
    if not caller.is_system_admin:
        raise SystemAreaHiddenError
    return caller


def _check_csrf(request: Request, services: ServicesDep, caller: AdminCaller) -> None:
    header = request.headers.get(CSRF_HEADER, "")
    cookie = read_cookie(request, CSRF_COOKIE, services.console) or ""
    if not header or not hmac.compare_digest(header, cookie) or not services.csrf.verify(header, caller.account_id):
        raise ForbiddenError


AccountDep = Annotated[AdminCaller, Depends(admit_account)]
AdminDep = Annotated[AdminCaller, Depends(admit_admin)]
SystemAdminDep = Annotated[AdminCaller, Depends(admit_system_admin)]
