"""Manual check of the reply agent on real Ollama and made-up mail: `uv run pytest -m ollama -s`."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from harness.agents.reply import ReplyWriter
from harness.agents.run import Run
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import ReplyDraft
from harness.storage import AuditRepository, Database, TaskRepository

pytestmark = pytest.mark.ollama


def drafts(tmp_path: Path, fixtures_dir: Path, email_id: str, *wishes: str) -> list[ReplyDraft]:
    load_env()
    database = Database(tmp_path / "harness.db")
    now = datetime.now().astimezone()
    inbox = FakeInbox.from_file(fixtures_dir / "emails" / "inbox.json", now)
    run = Run(
        run_id="run-1",
        inbox=inbox,
        settings=LlmSettings.from_env(),
        audit=AuditRepository(database),
        board=TaskBoard(TaskRepository(database)),
        now=now,
    )
    found = inbox.search([], now - timedelta(days=9), False).emails
    [email] = [email for email in found if email.id == email_id]

    async def write() -> list[ReplyDraft]:
        writer = ReplyWriter(run, email)
        return [await writer.write(wish) for wish in wishes]

    made = asyncio.run(write())
    for wish, draft in zip(wishes, made, strict=True):
        print(f"\n=== {email_id}: {wish or '(no idea)'}\n{draft.text}\n=== {draft.warnings}")
    return made


def test_a_rough_idea_is_followed(tmp_path: Path, fixtures_dir: Path) -> None:
    [draft] = drafts(
        tmp_path,
        fixtures_dir,
        "fake-meeting",
        "cant thursday, friday 10 ok? also ask who else joins",
    )
    text = draft.text.casefold()
    assert "friday" in text and "10" in text and "tom" in text
    assert "who" in text
    assert not draft.warnings


def test_a_refusal_stays_a_refusal(tmp_path: Path, fixtures_dir: Path) -> None:
    [draft] = drafts(
        tmp_path, fixtures_dir, "fake-deadline", "no, i wont sign before legal answers my question"
    )
    assert "legal" in draft.text.casefold() and "sofia" in draft.text.casefold()


def test_without_an_idea_nothing_is_promised(tmp_path: Path, fixtures_dir: Path) -> None:
    for email_id in ("fake-meeting", "fake-deadline"):
        [draft] = drafts(tmp_path, fixtures_dir, email_id, "")
        assert draft.has_gaps, "the user decides"


def test_a_change_keeps_the_rest(tmp_path: Path, fixtures_dir: Path) -> None:
    first, second, third = drafts(
        tmp_path,
        fixtures_dir,
        "fake-deadline",
        "yes will sign thursday morning, ask for the final pdf",
        "make it shorter",
        "wednesday instead of thursday",
    )
    assert "thursday" in first.text.casefold() and "pdf" in first.text.casefold()
    assert len(second.text) <= len(first.text)
    assert "wednesday" in third.text.casefold() and "pdf" in third.text.casefold()
    assert "thursday" not in third.text.casefold()


def test_another_language(tmp_path: Path, fixtures_dir: Path) -> None:
    [draft] = drafts(tmp_path, fixtures_dir, "fake-normal", "say thanks, write it in german")
    assert "dank" in draft.text.casefold()
