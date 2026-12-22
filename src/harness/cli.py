"""The `harness` command: ask one question, get one answer. Mail is made up until M1."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sqlite3
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from uuid import uuid4

from harness.agents.email import AgentOutputError, run_email_agent
from harness.connectors.gmail import FakeInbox
from harness.connectors.gmail.tools import describe_time
from harness.core.errors import ToolError
from harness.core.retention import delete_old_records, retention_days
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings, ModelCallError
from harness.schemas import MAX_GOAL_CHARS, EmailResult
from harness.storage import AuditRepository, Database, TaskRepository, database_path
from harness.storage.database import PROJECT_ROOT

FAKE_INBOX = PROJECT_ROOT / "tests" / "fixtures" / "emails" / "inbox.json"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="harness", description="Ask the email agent about a made-up inbox."
    )
    parser.add_argument("question", nargs="?", default="What needs my attention?")
    question: str = parser.parse_args(argv).question.strip()
    if not 0 < len(question) <= MAX_GOAL_CHARS:
        parser.error(f"the question must have 1 to {MAX_GOAL_CHARS} characters")

    with _quiet_adk():
        return _run(question)


@contextmanager
def _quiet_adk() -> Iterator[None]:
    """ADK prints a traceback for every failure. The short messages below are enough here."""
    adk = logging.getLogger("google_adk")
    propagate, silence = adk.propagate, logging.NullHandler()
    adk.propagate = False
    adk.addHandler(silence)
    try:
        yield
    finally:
        adk.propagate = propagate
        adk.removeHandler(silence)


def _run(question: str) -> int:
    try:
        load_env()
        settings = LlmSettings.from_env()
        keep_days = retention_days()
    except ValueError as error:  # these messages never quote a value
        return _fail(f"Settings problem: {error}")

    try:
        database = Database(database_path())
        delete_old_records(database, keep_days)
    except (OSError, sqlite3.Error) as error:
        return _fail(f"Cannot use the database {database_path()}: {type(error).__name__}")
    run_id = uuid4().hex
    now = datetime.now().astimezone()
    print(f"Asking {settings.model} about the made-up inbox...\n", flush=True)
    try:
        result = asyncio.run(
            run_email_agent(
                question,
                run_id=run_id,
                inbox=FakeInbox.from_file(FAKE_INBOX, now),
                settings=settings,
                audit=AuditRepository(database),
                board=TaskBoard(TaskRepository(database)),
                now=now,
            )
        )
    except ModelCallError as error:
        return _fail(f"{error}. Is Ollama running, and is the model installed? (run {run_id})")
    except (AgentOutputError, ToolError) as error:
        return _fail(f"The email agent gave up: {error} (run {run_id})")
    except KeyboardInterrupt:
        return _fail(f"Stopped (run {run_id})")
    except Exception as error:  # the message could quote an email
        return _fail(f"The run failed: {type(error).__name__} (run {run_id})")
    _print(render(result, now))
    _print(f"\nConfidence: {result.confidence}. Run {run_id}, saved in {database_path()}")
    return 0


def render(result: EmailResult, now: datetime) -> str:
    sources = {source.email_id: source for source in result.sources}
    lines = [_line(result.answer)]
    for item in result.items:
        source = sources[item.email_id]
        lines += [
            "",
            f"[{item.category}] {_line(source.subject)}",
            f"  From {_line(source.sender)}, {describe_time(source.received_at, now)}",
            f"  {_line(item.summary)}",
        ]
        if item.deadline:
            lines.append(f'  Deadline in the email: "{_line(item.deadline)}"')
    if result.left_out:
        lines += ["", f"Not read: {result.left_out} more matching emails did not fit."]
    return "\n".join(lines)


def _line(text: str) -> str:
    """On one line, so text from an email cannot pose as another entry."""
    return " ".join(text.split())


def _print(text: str) -> None:
    """Print without control characters, which could restyle or rewrite the terminal."""
    clean = "".join(char if char.isprintable() or char == "\n" else " " for char in text)
    encoding = (
        sys.stdout.encoding or "utf-8"
    )  # an older Windows console cannot show every character
    print(clean.encode(encoding, errors="replace").decode(encoding))


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
