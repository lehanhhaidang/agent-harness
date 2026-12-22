"""Allowlists of hosts: exact names, and `*.example.com` for subdomains."""

from collections.abc import Iterable


def host_allowed(host: str, allowed: Iterable[str]) -> bool:
    """Exact hosts match themselves; `*.example.com` matches its subdomains but not example.com."""
    name = host.lower().rstrip(".")
    for entry in allowed:
        if entry.startswith("*."):
            if name.endswith(entry[1:]) and name != entry[2:]:
                return True
        elif name == entry:
            return True
    return False
