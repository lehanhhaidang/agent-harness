"""Guarded fetching and address checks for custom tools (spec P3-04, items 1, 4, and 8)."""

import httpx

from libs.outbound_http import DEFAULT_HTTP_TIMEOUT, OutboundHttp, OutboundRefusedError, OutboundUrlCheck
from providers.tool.base import download
from providers.tool.web import USER_AGENT
from services.tools.custom_contracts import OpenApiFetchError, OpenApiTooLargeError, ToolUrlBlockedError

FETCH_TIMEOUT = DEFAULT_HTTP_TIMEOUT


class GuardedAddressChecker:
    def __init__(self, guard: OutboundUrlCheck) -> None:
        self._guard = guard

    def check(self, url: str) -> None:
        """Refuses a URL the policy refuses or whose host resolves to a denied address.

        A host that does not resolve yet is accepted: every call is checked again, so a name
        pointed at an internal address later is still refused then.
        """
        try:
            self._guard.check_url(url)
        except OutboundRefusedError as error:
            raise ToolUrlBlockedError from error
        except ValueError as error:
            raise ToolUrlBlockedError("The URL is not a valid http or https URL.") from error
        except OSError:
            return


class GuardedDocumentFetcher:
    def __init__(self, outbound: OutboundHttp) -> None:
        self._outbound = outbound

    def fetch(self, url: str, max_bytes: int) -> str:
        try:
            with self._outbound.client() as client:
                client.timeout = FETCH_TIMEOUT
                client.follow_redirects = True
                reply = download(
                    client, client.build_request("GET", url, headers={"User-Agent": USER_AGENT}), max_bytes
                )
        except OutboundRefusedError as error:
            raise ToolUrlBlockedError from error
        except httpx.HTTPError as error:
            raise OpenApiFetchError from error
        if reply.truncated:
            raise OpenApiTooLargeError
        if reply.response.status_code >= 400:
            raise OpenApiFetchError(f"The URL answered with status {reply.response.status_code}.")
        return reply.text()
