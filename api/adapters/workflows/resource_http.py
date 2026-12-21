"""Guard each request individually, including every next page. Reject automatic redirects."""

from dataclasses import dataclass
from typing import Any

import httpx

from libs.outbound_http import OutboundHttp, OutboundRefusedError
from services.workflows.resources import WebResponse
from services.workflows.run_contracts import NodeFailedError


@dataclass(frozen=True)
class GuardedResourceHttp:
    outbound: OutboundHttp
    max_bytes: int

    def request(self, method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None) -> WebResponse:
        try:
            target = httpx.URL(url)
            if target.userinfo or target.scheme not in ("https", "http") or not target.host:
                raise NodeFailedError("invalid_url")
            with (
                self.outbound.client() as client,
                client.stream(method, target, headers=headers, json=body, follow_redirects=False) as response,
            ):
                if not response.is_success:
                    raise NodeFailedError("http_status", f"HTTP {response.status_code}")
                data = bytearray()
                for chunk in response.iter_bytes():
                    if len(data) + len(chunk) > self.max_bytes:
                        raise NodeFailedError("response_too_large")
                    data.extend(chunk)
                safe = {
                    k: v
                    for k, v in response.headers.items()
                    if k in ("content-type", "content-length", "date", "last-modified")
                }
                return WebResponse(response.status_code, safe, bytes(data))
        except (OutboundRefusedError, httpx.HTTPError, httpx.InvalidURL, ValueError, OSError) as error:
            raise NodeFailedError("request_failed") from error
