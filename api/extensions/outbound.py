"""Outbound HTTP wiring: the operator's policy and a name resolver with a deadline."""

import logging

from ssrfguard.resolvers import UdpResolver, nameservers_from_resolv_conf

from configs import HarnessSettings
from libs.outbound_http import OutboundPolicy, Resolver

logger = logging.getLogger(__name__)


def build_outbound_policy(settings: HarnessSettings) -> OutboundPolicy:
    return OutboundPolicy(
        allowed_ports=settings.OUTBOUND_ALLOWED_PORTS,
        allowed_networks=settings.OUTBOUND_ALLOWED_NETWORKS,
        connect_timeout_seconds=settings.OUTBOUND_CONNECT_TIMEOUT_SECONDS,
        read_timeout_seconds=settings.OUTBOUND_READ_TIMEOUT_SECONDS,
        max_redirects=settings.OUTBOUND_MAX_REDIRECTS,
        proxy_url=settings.OUTBOUND_PROXY_URL,
    )


def build_resolver(settings: HarnessSettings) -> Resolver | None:
    """A resolver bounded by `OUTBOUND_DNS_TIMEOUT_SECONDS`, built from `/etc/resolv.conf`.

    The platform resolver (`getaddrinfo`) takes no timeout, so a hostile DNS server could hold a
    worker for as long as the platform allows. Containers always have `/etc/resolv.conf`; where it
    is missing (a Windows or macOS development machine) the platform resolver is used and a
    warning is logged. Either way every answer is still checked by the policy.
    """
    try:
        nameservers = nameservers_from_resolv_conf()
    except (OSError, ValueError):
        logger.warning("No usable /etc/resolv.conf; outbound name lookups have no deadline on this machine")
        return None
    return UdpResolver(nameservers=nameservers, timeout=settings.OUTBOUND_DNS_TIMEOUT_SECONDS)
