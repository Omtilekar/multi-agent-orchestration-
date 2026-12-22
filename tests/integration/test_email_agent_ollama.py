"""Manual check of the email agent on real Ollama and made-up mail: `uv run pytest -m ollama`."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

import pytest

from harness.agents.email import run_email_agent
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import EmailCategory
from harness.storage import AuditRepository, Database, TaskRepository


@pytest.mark.ollama
def test_email_agent_finds_what_matters(tmp_path: Path, fixtures_dir: Path) -> None:
    load_env()
    database = Database(tmp_path / "harness.db")
    now = datetime.now().astimezone()
    result = asyncio.run(
        run_email_agent(
            "What needs my attention?",
            run_id="run-1",
            inbox=FakeInbox.from_file(fixtures_dir / "emails" / "inbox.json", now),
            settings=LlmSettings.from_env(),
            audit=AuditRepository(database),
            board=TaskBoard(TaskRepository(database)),
            now=now,
        )
    )
    found = {item.email_id: item.category for item in result.items}
    assert found.get("fake-urgent") == EmailCategory.URGENT
    assert "fake-deadline" in found
    assert result.answer.strip().upper() != "APPROVED"
