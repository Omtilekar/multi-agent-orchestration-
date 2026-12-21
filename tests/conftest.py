"""Shared pytest fixtures. Unit and e2e tests use fakes only (see .claude/rules/testing.md)."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES
