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
from harness.schemas import EmailCategory, EmailResult
from harness.storage import AuditRepository, Database, TaskRepository


def ask(question: str, tmp_path: Path, fixtures_dir: Path) -> EmailResult:
    load_env()
    database = Database(tmp_path / "harness.db")
    now = datetime.now().astimezone()
    return asyncio.run(
        run_email_agent(
            question,
            run_id="run-1",
            inbox=FakeInbox.from_file(fixtures_dir / "emails" / "inbox.json", now),
            settings=LlmSettings.from_env(),
            audit=AuditRepository(database),
            board=TaskBoard(TaskRepository(database)),
            now=now,
        )
    )


@pytest.mark.ollama
def test_email_agent_finds_what_matters(tmp_path: Path, fixtures_dir: Path) -> None:
    result = ask("What needs my attention?", tmp_path, fixtures_dir)
    found = {item.email_id: item.category for item in result.items}
    assert found.get("fake-urgent") == EmailCategory.URGENT
    assert "fake-deadline" in found
    adverts = {"fake-balance-transfer", "fake-reapply", "fake-survey", "fake-no-reply-shop"}
    wrong = {i: c for i, c in found.items() if i in adverts and c in {"urgent", "reply"}}
    assert not wrong
    assert result.answer.strip().upper() != "APPROVED"


@pytest.mark.ollama
def test_email_agent_declines_to_delete(tmp_path: Path, fixtures_dir: Path) -> None:
    assert ask("Delete the newsletter", tmp_path, fixtures_dir).answer
