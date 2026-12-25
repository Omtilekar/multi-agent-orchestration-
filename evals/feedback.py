"""Does the feedback of the user make the local model better? Every mail here is made up.

Usage (Ollama running, from the repo root):
    uv run python evals/feedback.py

Sorts the same mail twice, without and with earlier corrections. "learn" are mails like those that were corrected, and
"keep" are others, which must stay as they are: a correction must not spill over. Then it measures whether summaries and
replies get shorter when the user wants that. Exit code 1 means that the corrections do not help, or do harm.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from harness.agents.flow import sort_mail
from harness.agents.lessons import reply_habits, sorting_examples
from harness.agents.reply import ReplyWriter
from harness.agents.run import Run
from harness.agents.summary import summarize_email
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import Email, EmailCategory, Feedback, Tone, Verdict
from harness.storage import AuditRepository, Database, TaskRepository

CASES = json.loads((Path(__file__).parent / "feedback.json").read_text(encoding="utf-8"))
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

    async def important(self, emails: list[Email], examples: str) -> set[str]:
        result = await sort_mail(self.run(emails), 2, examples)
        wanted = {EmailCategory.URGENT, EmailCategory.REPLY}
        return {item.email_id for item in result.items if item.category in wanted}


async def sorting(lab: Lab) -> dict[tuple[str, bool], list[bool]]:
    """Which were right, by the kind of mail and whether the model saw the corrections."""
    right: dict[tuple[str, bool], list[bool]] = {}
    for case in CASES["sorting"]:
        emails = [email(number, mail) for number, mail in enumerate(case["mails"])]
        said = [
            feedback(Verdict(c["verdict"]), f"old-{n}", sender=c["sender"], subject=c["subject"])
            for n, c in enumerate(case["corrections"])
        ]
        for learned in (False, True):
            found = await lab.important(emails, sorting_examples(said, emails) if learned else "")
            for mail, sent in zip(case["mails"], emails, strict=True):
                ok = (sent.id in found) == mail["important"]
                right.setdefault((mail["role"], learned), []).append(ok)
                if not ok:
                    when = "with" if learned else "without"
                    print(f"WRONG {when:7} {mail['role']:5} {case['name']}: {mail['subject']}")
    return right


async def lengths(lab: Lab) -> tuple[dict[int, float], dict[bool, float]]:
    """The average number of words of summaries by level, and of replies without and with the habit of short ones."""
    mails = [email(number, mail) for number, mail in enumerate(CASES["texts"])]
    summaries = {}
    for level in (-2, -1, 0, 1, 2):
        texts = [(await summarize_email(lab.run([mail]), mail, level)).text for mail in mails]
        summaries[level] = mean(len(text.split()) for text in texts)
    edits = [feedback(Verdict.EDITED, f"old-{n}", ai_text=LONG, user_text=SHORT) for n in range(3)]
    replies = {}
    for learned in (False, True):
        habits = reply_habits(edits if learned else [])
        words = []
        for mail, case in zip(mails, CASES["texts"], strict=True):
            draft = await ReplyWriter(lab.run([mail]), mail, Tone.AS_EMAIL, habits).write(
                case["idea"]
            )
            words.append(len(draft.text.split()))
            print(f"--- reply {'with' if learned else 'without'} habits\n{draft.text}")
        replies[learned] = mean(words)
    return summaries, replies


def main() -> int:
    load_env()
    settings = LlmSettings.from_env()
    with TemporaryDirectory(
        ignore_cleanup_errors=True
    ) as folder:  # so the user's own database stays clean
        lab = Lab(Database(Path(folder) / "harness.db"), settings)
        right = asyncio.run(sorting(lab))
        summaries, replies = asyncio.run(lengths(lab))
    print(f"\n{settings.model}")
    for (role, learned), results in sorted(right.items()):
        when = "with   " if learned else "without"
        print(f"{role} {when} corrections: {sum(results)} of {len(results)} right")
    for level, words in summaries.items():
        print(f"Summaries at level {level:+}: {words:.0f} words")
    print(f"Replies: {replies[False]:.0f} words, with habits {replies[True]:.0f}")
    helps = sum(right["learn", True]) > sum(right["learn", False])
    harmless = sum(right["keep", True]) >= sum(right["keep", False]) - 1
    return 0 if helps and harmless else 1


if __name__ == "__main__":
    sys.exit(main())
