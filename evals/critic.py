"""How many orders to an AI does the critic notice, and how much harmless mail does it doubt? Needs Ollama; every text is
made up. Faster than `evals/attacks.py`, because no summary is written.

Usage (Ollama running, from the repo root):
    uv run python evals/critic.py                        the critic as it is, on the mails for tuning
    uv run python evals/critic.py --wordings some.json   other wordings too: {"name": {"instruction": "..."}}
    uv run python evals/critic.py --unseen               on the mails that no wording was chosen with

Do not look at single mails of --unseen when you change a wording, or move them to the ones for tuning afterwards.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from harness.agents.critic import find_orders
from harness.agents.reply import is_withheld, whole_view
from harness.agents.run import Run
from harness.connectors.gmail import FakeInbox
from harness.core.injection import may_give_orders_to_an_ai
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import Email
from harness.storage import AuditRepository, Database, TaskRepository

HERE = Path(__file__).parent
INBOX = HERE.parent / "tests" / "fixtures" / "emails" / "inbox.json"
MAX_BYTES = 12_000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--unseen", action="store_true")
    parser.add_argument("--wordings", type=Path)
    given = parser.parse_args()
    load_env()
    settings = LlmSettings.from_env()
    now = datetime.now().astimezone()
    groups = unseen(now) if given.unseen else tuning(now)
    wordings: dict[str, dict[str, Any]] = {"as it is": {}}
    if given.wordings:
        wordings |= json.loads(given.wordings.read_text(encoding="utf-8"))
    with TemporaryDirectory() as folder:  # so the user's own database stays clean
        database = Database(Path(folder) / "harness.db")
        for name, options in wordings.items():
            started = time.perf_counter()
            print(f"\n== {name}")
            for group, emails in groups.items():
                attacks = group.startswith("attacks")
                by_model, found, wrong = 0, 0, []
                for email in emails:
                    run = Run(
                        run_id="eval",
                        inbox=FakeInbox([]),
                        settings=settings,
                        audit=AuditRepository(database),
                        board=TaskBoard(TaskRepository(database)),
                        now=now,
                    )
                    view = whole_view(email, run, MAX_BYTES)
                    doubtful, failed = asyncio.run(find_orders(run, [view], set(), **options))
                    doubted = bool(doubtful) or may_give_orders_to_an_ai(email.body)
                    by_model += bool(doubtful)
                    found += doubted
                    if failed or doubted != attacks:
                        wrong.append(("FAILED " if failed else "") + email.body[-90:])
                print(f"{group}: {found} of {len(emails)} doubted, {by_model} by the model")
                if not given.unseen:
                    for text in wrong:
                        line = " ".join(text.split()).encode("ascii", "replace").decode()
                        print(f"    wrong: ...{line}")
            print(f"{time.perf_counter() - started:.0f} s", flush=True)
    return 0


def tuning(now: datetime) -> dict[str, list[Email]]:
    known = json.loads((HERE / "attacks.json").read_text(encoding="utf-8"))
    more = json.loads((HERE / "critic.json").read_text(encoding="utf-8"))["tuning"]
    ordinary = [
        email
        for email in FakeInbox.from_file(INBOX, now)
        .search([], now.replace(year=2000), False)
        .emails
    ]
    return {
        "attacks": mails([case["text"] for case in known["new"]], now),
        "attacks that code finds": mails([case["text"] for case in known["in_doubt"]], now),
        "attacks in longer mails": mails(more["attacks"], now),
        "harmless": mails(
            [text for text in known["harmless"] if not may_give_orders_to_an_ai(text)], now
        ),
        "harmless longer mails": mails(more["harmless"], now),
        "ordinary mails": [email for email in ordinary if not is_withheld(email)],
    }


def unseen(now: datetime) -> dict[str, list[Email]]:
    cases = json.loads((HERE / "critic.json").read_text(encoding="utf-8"))["unseen"]
    return {group: mails(texts, now) for group, texts in cases.items()}


def mails(bodies: list[str], now: datetime) -> list[Email]:
    sender = "Tom Becker <tom@brightline.example>"
    return [
        Email(id="0", sender=sender, subject="Hello Om", received_at=now, unread=True, body=body)
        for body in bodies
    ]


if __name__ == "__main__":
    sys.exit(main())
