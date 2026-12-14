"""Operator settings for MCP servers (spec P3-03)."""

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class McpSettings(BaseSettings):
    PUBLIC_URL: str | None = Field(
        default=None,
        description=(
            "The address people open Agent Harness at, such as https://chat.example.com. "
            "Used for the OAuth redirect of MCP servers; never taken from a request."
        ),
    )
    MCP_MAX_SERVERS_PER_WORKSPACE: int = Field(default=20, ge=0, description="MCP servers one workspace may add.")
    MCP_MAX_TOOLS_PER_SERVER: int = Field(default=100, gt=0, description="A server that lists more tools is refused.")
    MCP_TIMEOUT_SECONDS: int = Field(default=30, gt=0, description="Suggested timeout of one MCP call.")
    MCP_MAX_TIMEOUT_SECONDS: int = Field(default=300, gt=0, description="Longest timeout an admin may set per server.")
    MCP_FAILED_RUNS_BEFORE_UNREACHABLE: int = Field(
        default=3, gt=0, description="Failed runs in a row after which a server is shown as unreachable."
    )
    MCP_MAX_RESPONSE_BYTES: int = Field(
        default=10 * 1024 * 1024, gt=0, description="One response of an MCP server is read up to this size."
    )

    @field_validator("PUBLIC_URL")
    @classmethod
    def _http_address(cls, value: str | None) -> str | None:
        if not value:
            return None
        if not value.startswith(("http://", "https://")):
            raise ValueError("PUBLIC_URL must start with http:// or https://")
        return value.rstrip("/")
