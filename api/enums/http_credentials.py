"""Saved credentials for HTTP requests of workflows."""

from enum import StrEnum


class HttpCredentialKind(StrEnum):
    """Where a request carries the credential."""

    BEARER = "bearer"
    BASIC = "basic"
    HEADER = "header"
    QUERY = "query"
