"""Shared fixtures."""

import pytest

from configs import HarnessSettings

TEST_SECRET_KEY = "test-secret-key-that-is-long-enough-0001"


@pytest.fixture
def settings() -> HarnessSettings:
    """Settings built from explicit values, ignoring the environment and any `.env` file."""
    return HarnessSettings(
        HARNESS_SECRET_KEY=TEST_SECRET_KEY,
        _env_file=None,
    )
