"""Shared fixtures."""

import pytest

from configs import DawkeepSettings

TEST_SECRET_KEY = "test-secret-key-that-is-long-enough-0001"


@pytest.fixture
def settings() -> DawkeepSettings:
    """Settings built from explicit values, ignoring the environment and any `.env` file."""
    return DawkeepSettings(
        DAWKEEP_SECRET_KEY=TEST_SECRET_KEY,
        _env_file=None,
    )
