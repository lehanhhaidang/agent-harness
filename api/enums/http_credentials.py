"""Saved credentials for HTTP requests of workflows."""

from enum import StrEnum


class HttpCredentialKind(StrEnum):
    """Where a request carries the credential."""

    BEARER = "bearer"
    BASIC = "basic"
    HEADER = "header"
    HEADERS = "headers"
    """Several headers at once."""
    QUERY = "query"
    OAUTH2_CLIENT = "oauth2_client"
    """A token obtained with a client id and secret, sent as `BEARER`."""
    OAUTH2_USER = "oauth2_user"
    """A token of the account an admin signed in with, sent as `BEARER` (spec W11-03)."""
