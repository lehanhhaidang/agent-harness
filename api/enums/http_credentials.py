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
