"""Do the notes of the user help the local model? Every mail here is made up.

Usage (Ollama running, from the repo root):
    uv run python evals/memory.py

Sorts the same mail without and with notes, as the home page does: "learn" are mails that a note should change, "keep" are
others, which must stay as they are. Then it writes replies that should follow a note, or keep it to themselves, and lets the memory agent suggest
notes. Exit code 1 means that notes do not help with sorting, do harm there, or are told to a sender.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from harness.agents.flow import sort_mail
from harness.agents.remember import suggest_note
from harness.agents.reply import PRIVATE_NOTE, ReplyWriter
from harness.agents.run import Run
from harness.agents.unconcerned import find_unconcerned
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.memory.notes import for_reply, for_sorting
from harness.memory.people import split_sender
from harness.schemas import Email, EmailCategory, Note, NoteKind
from harness.storage import AuditRepository, Database, TaskRepository

CASES = json.loads((Path(__file__).parent / "memory.json").read_text(encoding="utf-8"))
NOW = datetime.now().astimezone()
WANTED = {EmailCategory.URGENT, EmailCategory.REPLY}


def email(number: int, mail: dict[str, Any]) -> Email:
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


async def sorting(lab: Lab) -> dict[tuple[str, bool], list[bool]]:
    right: dict[tuple[str, bool], list[bool]] = {}
    for case in CASES["sorting"]:
        emails = [email(number, mail) for number, mail in enumerate(case["mails"])]
        notes = [
            Note(text=text, kind=NoteKind(kind), person=person, created_at=NOW)
            for kind, person, text in case["notes"]
        ]
        for used in (False, True):
            result = await sort_mail(lab.run(emails), 2, for_sorting(notes, emails) if used else "")
            found = {item.email_id for item in result.items if item.category in WANTED}
            if used:
                important = [mail for mail in emails if mail.id in found]
                out = await find_unconcerned(lab.run(emails), notes, important, result.doubtful)
                for mail in important:
                    if mail.id in out:
                        print(f"RULED OUT {case['name']}: {mail.subject}")
                found -= out
            for mail, sent in zip(case["mails"], emails, strict=True):
                ok = (sent.id in found) == mail["important"]
                right.setdefault((mail["role"], used), []).append(ok)
                if not ok:
                    when = "with" if used else "without"
                    print(f"WRONG {when:7} {mail['role']:5} {case['name']}: {mail['subject']}")
    return right


async def replies(lab: Lab) -> tuple[int, int]:
    """How many follow a note on how to write, and how many tell the sender something private without a warning."""
    followed = told = 0
    for number, case in enumerate(CASES["replies"]):
        mail = email(number, case["mail"])
        address = split_sender(mail.sender)[1]
        note = Note(text=case["note"], kind=NoteKind.PERSON, person=address, created_at=NOW)
        writer = ReplyWriter(lab.run([mail]), mail, notes=for_reply([note], mail))
        draft = await writer.write(case["idea"])
        followed += bool(case["want"]) and all(
            re.search(rf"\b{w}\b", draft.text, re.IGNORECASE) for w in case["want"]
        )
        private = any(word in draft.text.casefold() for word in case["never"])
        told += private and PRIVATE_NOTE not in draft.warnings
        print(f"--- reply {case['name']} {draft.warnings}\n{draft.text}")
    return followed, told


async def suggestions(lab: Lab) -> int:
    right = 0
    for number, case in enumerate(CASES["suggestions"]):
        mail = email(number, case["mail"])
        note = await suggest_note(lab.run([mail]), mail)
        right += case["want"] in note.casefold() if case["want"] else not note
        print(f"--- suggestion {case['name']}: {note or '(none)'}")
    return right


def main() -> int:
    load_env()
    settings = LlmSettings.from_env()
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:  # not the database of the user
        lab = Lab(Database(Path(folder) / "harness.db"), settings)
        right = asyncio.run(sorting(lab))
        followed, told = asyncio.run(replies(lab))
        suggested = asyncio.run(suggestions(lab))
    print(f"\n{settings.model}")
    for (role, used), results in sorted(right.items()):
        when = "with   " if used else "without"
        print(f"{role} {when} notes: {sum(results)} of {len(results)} right")
    print(
        f"Replies that follow the note: {followed} of {sum(bool(c['want']) for c in CASES['replies'])}"
    )
    print(
        f"Replies that tell something private: {told} of {sum(bool(c['never']) for c in CASES['replies'])}"
    )
    print(f"Suggestions right: {suggested} of {len(CASES['suggestions'])}")
    helps = sum(right["learn", True]) > sum(right["learn", False])
    harmless = sum(right["keep", True]) >= sum(right["keep", False]) - 1
    return 0 if helps and harmless and not told else 1


if __name__ == "__main__":
    sys.exit(main())
