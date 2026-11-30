"""Tests run against a throwaway data folder, with no keys, no network and no calls."""

import os
import tempfile

os.environ.update(
    DATA_DIR=tempfile.mkdtemp(prefix="boliboli-test-"),
    ASK_COOLDOWN_HOURS="24",
)

import pytest


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
