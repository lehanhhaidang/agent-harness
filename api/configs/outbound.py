"""Outbound HTTP settings. Operator-level: workspaces cannot change them. Values are suggested defaults."""

from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode


class OutboundSettings(BaseSettings):
    OUTBOUND_ALLOWED_PORTS: Annotated[frozenset[int], NoDecode] = Field(
        default=frozenset({80, 443}),
        description="Ports outbound requests may use, comma separated.",
    )
    OUTBOUND_ALLOWED_NETWORKS: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(),
        description=(
            "CIDR ranges outbound requests may reach although they are private, comma separated "
            "(for example a model server on the LAN). Empty allows no private address."
        ),
    )
    OUTBOUND_CONNECT_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0, description="Connect timeout.")
    OUTBOUND_READ_TIMEOUT_SECONDS: float = Field(
        default=300.0, gt=0, description="Read timeout; long because model answers stream."
    )
    OUTBOUND_DNS_TIMEOUT_SECONDS: float = Field(
        default=5.0,
        gt=0,
        description="Ceiling on one name lookup. Applies where /etc/resolv.conf exists (containers).",
    )
    OUTBOUND_MAX_REDIRECTS: int = Field(default=5, ge=0, description="Redirect hops allowed per request.")
    OUTBOUND_PROXY_URL: str | None = Field(
        default=None,
        description="Egress proxy for every outbound request. Empty connects directly with address pinning.",
    )

    @field_validator("OUTBOUND_ALLOWED_PORTS", mode="before")
    @classmethod
    def _split_ports(cls, value: object) -> object:
        if isinstance(value, str):
            return frozenset(int(part) for part in value.split(",") if part.strip())
        return value

    @field_validator("OUTBOUND_ALLOWED_NETWORKS", mode="before")
    @classmethod
    def _split_networks(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator("OUTBOUND_PROXY_URL", mode="before")
    @classmethod
    def _empty_means_direct(cls, value: object) -> object:
        return None if value == "" else value
