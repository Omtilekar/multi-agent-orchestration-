"""Shared pytest fixtures. Unit and e2e tests use fakes only (see .claude/rules/testing.md)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# Same as harness.llm.client, for tests that import litellm themselves: no network on import.
os.environ["LITELLM_MODE"] = "PRODUCTION"
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def no_real_slack(monkeypatch: pytest.MonkeyPatch) -> None:
    """On the user's PC, a test that asks without `--fake` would else read their real Slack."""
    monkeypatch.setattr("harness.connectors.slack.auth.read_entry", lambda entry: None)


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES
