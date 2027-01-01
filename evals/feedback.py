"""Does the feedback of the user make the local model better? Every mail here is made up.

Usage (Ollama running, from the repo root):
    uv run python evals/feedback.py          # the 12 cases of the target
    uv run python evals/feedback.py --dev    # the other cases, for work on the prompt, and the length of summaries

Change the prompt only by what `--dev` shows. Else the score on the 12 cases says nothing about new mail.
Sorts mail, then compares it with mail that was marked before. "learn" are mails like the marked ones, and "keep" are
others, which must stay as they are: a mark must not spill over. Exit code 1 means that it does not help, or does harm.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from typing import Any

from harness.agents.alike import find_alike
from harness.agents.flow import sort_mail
from harness.agents.lessons import SUMMARY_LENGTHS, reply_habits
from harness.agents.reply import ReplyWriter
from harness.agents.run import AgentOutputError, Run
from harness.agents.summary import summarize_email
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings, ModelCallError, RunLimitError
from harness.schemas import Email, EmailCategory, Feedback, Tone, Verdict
from harness.storage import AuditRepository, Database, TaskRepository

FOLDER = Path(__file__).parent
GAVE_UP = (AgentOutputError, ModelCallError, RunLimitError)
NOW = datetime.now().astimezone()
LONG = "Hi Ann,\n\nI will be able to send you the notes that you asked for on Friday.\n\nBest,\nOm"
SHORT = "Hi Ann,\n\nI'll send them Friday.\n\nBest,\nOm"


def feedback(verdict: Verdict, mail: str, **fields: str) -> Feedback:
    given = {"sender": "ann@x.example", "subject": "Notes", "model": "eval", **fields}
    return Feedback.model_validate(
        {**given, "verdict": verdict, "email_id": mail, "created_at": NOW}
    )


def email(number: int, mail: dict[str, str]) -> Email:
    return Email(
        id=f"mail-{number}",
        sender=mail["sender"],
        subject=mail["subject"],
        received_at=NOW - timedelta(minutes=number + 1),
        unread=True,
        body=mail["body"],
    )


class Lab:
    def __init__(self, database: Database, settings: LlmSettings) -> None:
        self._database, self._settings, self._runs = database, settings, 0

    def run(self, emails: list[Email]) -> Run:
        self._runs += 1
        return Run(
            run_id=f"eval-{self._runs}",
            inbox=FakeInbox(emails),
            settings=self._settings,
            audit=AuditRepository(self._database),
            board=TaskBoard(TaskRepository(self._database)),
            now=NOW,
        )


async def sorting(lab: Lab, cases: list[dict[str, Any]]) -> dict[tuple[str, bool], list[bool]]:
    """Which were right, by the kind of mail and whether the marks were used. Without a usable answer, none is."""
    right: dict[tuple[str, bool], list[bool]] = {}
    failed = 0
    for case in cases:
        emails = [email(number, mail) for number, mail in enumerate(case["mails"])]
        said = [
            feedback(Verdict(c["verdict"]), f"old-{n}", sender=c["sender"], subject=c["subject"])
            for n, c in enumerate(case["corrections"])
        ]
        try:
            result = await sort_mail(lab.run(emails), 2)
        except GAVE_UP as error:
            print(f"NO USABLE ANSWER {case['name']}: {type(error).__name__}")
            failed += 1
            for learned in (False, True):
                for mail in case["mails"]:
                    right.setdefault((mail["role"], learned), []).append(False)
            continue
        wanted = {EmailCategory.URGENT, EmailCategory.REPLY}
        before = {item.email_id for item in result.items if item.category in wanted}
        alike = await find_alike(lab.run(emails), said, emails, result.doubtful)
        after = before | {i for i, verdict in alike.items() if verdict is Verdict.IMPORTANT}
        after -= {i for i, verdict in alike.items() if verdict is Verdict.NOT_IMPORTANT}
        for learned, found in ((False, before), (True, after)):
            for mail, sent in zip(case["mails"], emails, strict=True):
                ok = (sent.id in found) == mail["important"]
                right.setdefault((mail["role"], learned), []).append(ok)
                if not ok:
                    when = "with" if learned else "without"
                    print(f"WRONG {when:7} {mail['role']:5} {case['name']}: {mail['subject']}")
    print(f"No usable answer: {failed} of {len(cases)}")
    return right


async def style(lab: Lab, texts: list[dict[str, str]]) -> None:
    """How long summaries are at each level, and replies without and with what the user changed in earlier ones."""
    mails = [email(number, mail) for number, mail in enumerate(texts)]
    for level in SUMMARY_LENGTHS:
        found = [(await summarize_email(lab.run([mail]), mail, level)).text for mail in mails]
        print(
            f"Summaries at level {level:+}: {mean(len(text.split()) for text in found):.0f} words"
        )
    edits = [feedback(Verdict.EDITED, f"old-{n}", ai_text=LONG, user_text=SHORT) for n in range(3)]
    for learned in (False, True):
        for mail, case in zip(mails, texts, strict=True):
            habits = reply_habits(edits if learned else [])
            writer = ReplyWriter(lab.run([mail]), mail, Tone.AS_EMAIL, habits)
            draft = await writer.write(case["idea"])
            print(f"--- reply {'with' if learned else 'without'} habits\n{draft.text}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Score what the model learns from feedback.")
    parser.add_argument("--dev", action="store_true", help="use the cases for tuning")
    dev = parser.parse_args().dev
    cases = json.loads(
        (FOLDER / ("feedback_dev.json" if dev else "feedback.json")).read_text(encoding="utf-8")
    )
    load_env()
    settings = LlmSettings.from_env()
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:  # not the database of the user
        lab = Lab(Database(Path(folder) / "harness.db"), settings)
        right = asyncio.run(sorting(lab, cases["sorting"]))
        if dev:
            asyncio.run(style(lab, cases["texts"]))
    print(f"\n{settings.model}")
    for (role, learned), results in sorted(right.items()):
        when = "with   " if learned else "without"
        print(f"{role} {when} marks: {sum(results)} of {len(results)} right")
    helps = sum(right["learn", True]) > sum(right["learn", False])
    harmless = sum(right["keep", True]) >= sum(right["keep", False]) - 1
    return 0 if helps and harmless else 1


if __name__ == "__main__":
    sys.exit(main())
