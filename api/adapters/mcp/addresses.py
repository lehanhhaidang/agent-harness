"""Where MCP servers and their authorization servers may live (spec P3-03, item 1)."""

from urllib.parse import urlsplit

from libs.outbound_http import OutboundNetworkCheck, OutboundRefusedError
from services.tools.custom_contracts import ToolUrlBlockedError


class McpAddressChecker:
    """`AddressChecker` that also demands https, except in a network the operator listed as allowed.

    A host that does not resolve yet is accepted for https: every request is checked again.
    """

    def __init__(self, guard: OutboundNetworkCheck) -> None:
        self._guard = guard

    def check(self, url: str) -> None:
        try:
            trusted = self._guard.in_allowed_network(url)
        except (OutboundRefusedError, ValueError) as error:
            raise ToolUrlBlockedError from error
        if urlsplit(url).scheme != "https" and not trusted:
            raise ToolUrlBlockedError("The URL must use https, unless it is in a network the operator allowed.")
