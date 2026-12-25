"""Manual check of the meetings agent on real Ollama and made-up mail: `uv run pytest -m ollama -s`."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

import pytest

from harness.agents.meetings import find_meetings, times_in
from harness.agents.run import Run
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import Email
from harness.storage import AuditRepository, Database, TaskRepository

pytestmark = pytest.mark.ollama

CASES = [
    ("Can we meet on Thursday at 2 pm to go through the numbers?", [1]),
    ("Legal closes the file by Friday at 5 pm. Please sign it before then.", []),
    ("I could do Tuesday at 10 am or Wednesday at 3:30 pm. What suits you?", [1, 2]),
    ("Please send me the slides by Monday 9 am. Then let's have a call on Tuesday at 11 am.", [2]),
    ("Our office is open on Friday from 9 am to 1 pm. Come by any time to pick up the keys.", []),
    ("Confirmed: your appointment with Dr. Lee is on January 20 at 8:45 am.", [1]),
    ("Tomorrow at 4 pm does not work for me. How about Friday at 4 pm instead?", [2]),
    ("Your package arrives tomorrow between 2 and 4 pm.", []),
    ("Your interview for the internship is scheduled for Monday at 1:30 pm on Zoom.", [1]),
    ("The site is down for maintenance on Sunday from 1 am to 3 am.", []),
    ("Dinner at our place on Saturday at 7 pm? Raj is coming too.", [1]),
    ("The meeting on Thursday at 3 pm is cancelled. I will send a new date.", []),
    ("The sale ends tomorrow at noon, so buy your tickets today.", []),
    ("Office hours moved: I can see you on Wednesday at 12:15 pm, room 204.", [1]),
    ("Ana and Lee meet on Tuesday at 2 pm. You do not need to be there.", []),
    ("Lass uns reden: 2027-12-14 um 15:00?", [1]),
]


def test_meetings_are_told_from_other_times(tmp_path: Path) -> None:
    load_env()
    database = Database(tmp_path / "harness.db")
    now = datetime.now().astimezone()
    right = 0
    for number, (body, expected) in enumerate(CASES):
        run = Run(
            run_id=f"run-{number}",
            inbox=FakeInbox([]),
            settings=LlmSettings.from_env(),
            audit=AuditRepository(database),
            board=TaskBoard(TaskRepository(database)),
            now=now,
        )
        email = Email(
            id=str(number),
            sender="Tom Becker <tom@brightline.example>",
            subject="Hello Om",
            received_at=now,
            unread=True,
            body=f"Hi Om,\n\n{body}\n\nBest,\nTom",
        )
        times = times_in(email, now)
        found = asyncio.run(find_meetings(run, email))
        picked = [n for n, time in enumerate(times, 1) if time in found.times]
        assert found.checked
        right += picked == expected
        print(f"{'ok ' if picked == expected else 'BAD'} {picked} for {expected}: {body}")
    print(f"{right} of {len(CASES)} right")
    assert right >= len(CASES) - 2
