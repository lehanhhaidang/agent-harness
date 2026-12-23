"""Admin session settings. Values are suggested defaults for a self-hosted install."""

from pydantic import Field
from pydantic_settings import BaseSettings


class AuthSettings(BaseSettings):
    ACCESS_TOKEN_TTL_SECONDS: int = Field(default=3600, gt=0, description="Lifetime of the admin access token.")
    REFRESH_TOKEN_TTL_SECONDS: int = Field(default=30 * 24 * 3600, gt=0, description="Lifetime of a refresh token.")
    LOGIN_MAX_FAILURES: int = Field(default=5, gt=0, description="Failed sign-ins per email before a lockout.")
    LOGIN_LOCKOUT_SECONDS: int = Field(default=900, gt=0, description="How long a locked email must wait.")
    WIDGET_TOKEN_TTL_SECONDS: int = Field(default=3600, gt=0, description="Lifetime of a widget session token.")
    DEPLOYMENT_MAX_PER_APP: int = Field(default=20, gt=0, description="Maximum deployments one app may have.")
    CHANNEL_MAX_PER_WORKSPACE: int = Field(
        default=20, gt=0, description="Maximum channel connections one workspace may configure."
    )
    HTTP_CREDENTIAL_MAX_PER_WORKSPACE: int = Field(
        default=50, gt=0, description="Maximum saved credentials for HTTP requests one workspace may have."
    )
    DEPLOYMENT_MAX_SIGNING_KEYS: int = Field(
        default=5, gt=0, description="Maximum active ES256 signing keys per deployment."
    )
    ALLOW_REGISTER: bool = Field(
        default=False,
        description="Let anyone create an account with its own workspace. Off: only admins add accounts.",
    )
    REGISTER_MAX_PER_IP_PER_HOUR: int = Field(
        default=5, ge=0, description="Sign-ups one IP address may make per hour (0: no limit)."
    )
    COOKIE_SECURE: bool = Field(
        default=False,
        description="Serve session cookies with Secure and the __Host- prefix. Must be true behind HTTPS.",
    )
