"""Well-known apps an admin can add as an MCP server without looking up its address.

Data only: a chosen app becomes an ordinary server, whose tools an admin still reviews one by one. An app is
listed only when its vendor documents the address, the sign-in, and that a self-hosted client may use it.
"""

from dataclasses import dataclass

from enums.mcp import McpAppId, McpAuthKind

GOOGLE_GUIDE = "https://developers.google.com/workspace/guides/configure-mcp-servers"


@dataclass(frozen=True, slots=True)
class McpApp:
    id: McpAppId
    name: str
    url: str
    auth: McpAuthKind
    """`headers` means a token sent as `Authorization: Bearer`."""
    docs_url: str
    needs_client: bool = False
    """The vendor registers no clients by itself: the admin creates one there and enters its id and secret."""
    scope: str = ""
    """Asked for at sign-in. Empty: the scopes the server suggests."""


def _google(app_id: McpAppId, name: str, host: str, *scopes: str) -> McpApp:
    """`v1self` is Google's address for clients without form elicitation. `offline_access` keeps the sign-in
    working after the first hour."""
    return McpApp(
        id=app_id,
        name=name,
        url=f"https://{host}.googleapis.com/mcp/v1self",
        auth=McpAuthKind.OAUTH,
        docs_url=GOOGLE_GUIDE,
        needs_client=True,
        scope=" ".join([*(f"https://www.googleapis.com/auth/{scope}" for scope in scopes), "offline_access"]),
    )


MCP_APPS = (
    McpApp(
        id=McpAppId.ATLASSIAN,
        name="Atlassian",
        # Without `tools=all` one generic tool runs every action, and approving it would approve them all.
        url="https://mcp.atlassian.com/v2/mcp?tools=all",
        auth=McpAuthKind.OAUTH,
        docs_url="https://support.atlassian.com/security-and-access-policies/docs/"
        "available-atlassian-mcp-server-domains/",
    ),
    McpApp(
        id=McpAppId.GITHUB,
        name="GitHub",
        url="https://api.githubcopilot.com/mcp/",
        auth=McpAuthKind.HEADERS,
        docs_url="https://github.com/github/github-mcp-server/blob/main/docs/remote-server.md",
    ),
    _google(McpAppId.GMAIL, "Gmail", "gmailmcp", "gmail.readonly", "gmail.compose", "gmail.modify"),
    _google(
        McpAppId.GOOGLE_CALENDAR,
        "Google Calendar",
        "calendarmcp",
        "calendar.calendarlist.readonly",
        "calendar.events.freebusy",
        "calendar.events.readonly",
        "calendar.events",
    ),
    _google(McpAppId.GOOGLE_DRIVE, "Google Drive", "drivemcp", "drive.readonly", "drive.file"),
    McpApp(
        id=McpAppId.LINEAR,
        name="Linear",
        url="https://mcp.linear.app/mcp",
        auth=McpAuthKind.OAUTH,
        docs_url="https://linear.app/docs/mcp",
    ),
    McpApp(
        id=McpAppId.NOTION,
        name="Notion",
        url="https://mcp.notion.com/mcp",
        auth=McpAuthKind.OAUTH,
        docs_url="https://developers.notion.com/docs/get-started-with-mcp",
    ),
)
