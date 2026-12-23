import pytest

from libs.hosts import host_allowed


@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        ("api.example.com", True),
        ("API.Example.com.", True),
        ("a.shop.vn", True),
        ("a.b.shop.vn", True),
        ("shop.vn", False),
        ("evilshop.vn", False),
        ("api.example.com.evil.com", False),
        ("example.com", False),
    ],
)
def test_exact_hosts_and_subdomain_patterns(host: str, allowed: bool) -> None:
    assert host_allowed(host, ("api.example.com", "*.shop.vn")) is allowed
