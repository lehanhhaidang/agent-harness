"""The client's IP address, as uvicorn's proxy-header handling resolved it.

uvicorn runs with `--proxy-headers`: its `ProxyHeadersMiddleware` replaces the connection's address with the
first untrusted address from the right of `X-Forwarded-For`, trusting only proxies listed in
`FORWARDED_ALLOW_IPS`. The app reads the result and never parses the header itself.
"""

from typing import Annotated

from fastapi import Depends, Request


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


ClientIpDep = Annotated[str, Depends(client_ip)]
