"""Tests run in SIM mode against a throwaway data folder, with no keys and no network."""

import os
import tempfile

os.environ.update(
    MODE="sim",
    DATA_DIR=tempfile.mkdtemp(prefix="boliboli-test-"),
    ASK_COOLDOWN_HOURS="24",
)

import pytest


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
