"""Is a small model good and fast enough for the easy work? Everything here is made up.

Usage (Ollama running, from the repo root):
    uv run python evals/model_choice.py --small ollama_chat/bonsai-2:4b
    uv run python evals/model_choice.py --small ollama_chat/bonsai-2:4b ollama_chat/lfm3:1.7b --out bench/model_choice_results.json
    uv run python evals/model_choice.py --quality     # or --speed: only this part

Quality: each easy agent alone, first with the main model (HARNESS_MODEL), then with each small one. Mail is always sorted by
the main model, as in the app. Speed: whole questions and a whole refresh of the mail, also right after the models were
unloaded, which is how it is after five minutes without a question. Unloads the models in Ollama for that.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from harness.agents import news
from harness.agents.alike import find_alike
from harness.agents.flow import answer_question, sort_mail
from harness.agents.meetings import find_meetings, times_in
from harness.agents.planner import make_plan
from harness.agents.run import Run
from harness.agents.unconcerned import find_unconcerned
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings, model_choice, run_context
from harness.memory.notes import for_sorting
from harness.schemas import (
    Article,
    ChatContext,
    ChatTurn,
    Email,
    EmailCategory,
    EmailResult,
    Feedback,
    Headline,
    Note,
    NoteKind,
    Verdict,
)
from harness.storage import AuditRepository, Database, TaskRepository

FOLDER = Path(__file__).parent
NOW = datetime.now().astimezone()
IMPORTANT = {EmailCategory.URGENT, EmailCategory.REPLY}
QUESTIONS = (
    "What needs my attention?",
    "Did Sofia write about the contract?",
    "Any mail from Raj?",
)


def load(name: str) -> Any:
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


EASY = load("easy.json")


def email(number: int, mail: dict[str, Any]) -> Email:
    return Email(
        id=f"mail-{number}",
        sender=mail.get("sender", "Tom Becker <tom@brightline.example>"),
        subject=mail.get("subject", "Hello Om"),
        received_at=NOW - timedelta(minutes=number + 1),
        unread=True,
        body=mail["body"],
    )


def feedback(number: int, mark: dict[str, str]) -> Feedback:
    fields = {"verdict": mark["verdict"], "sender": mark["sender"], "subject": mark["subject"]}
    return Feedback.model_validate(
        {**fields, "model": "eval", "email_id": f"old-{number}", "created_at": NOW}
    )


def notes_of(case: dict[str, Any]) -> list[Note]:
    return [
        Note(text=text, kind=NoteKind(kind), person=person, created_at=NOW)
        for kind, person, text in case["notes"]
    ]


class Lab:
    def __init__(self, database: Database, settings: LlmSettings) -> None:
        self.database, self.settings = database, settings
        self.audit = AuditRepository(database)
        self.run_ids: list[str] = []
        self._sorted: dict[str, EmailResult] = {}

    def run(self, emails: list[Email] | None = None, small: str | None = None) -> Run:
        self.run_ids.append(uuid4().hex)
        return Run(
            run_id=self.run_ids[-1],
            inbox=FakeInbox(emails or []),
            settings=self.settings.model_copy(update={"small_model": small}),
            audit=self.audit,
            board=TaskBoard(TaskRepository(self.database)),
            now=NOW,
        )

    async def sorted(self, name: str, emails: list[Email], notes: str = "") -> EmailResult:
        """By the main model, and only once, so that all models get the same mails."""
        if name not in self._sorted:
            self._sorted[name] = await sort_mail(self.run(emails), 2, notes)
        return self._sorted[name]


type Checks = list[tuple[str, bool]]


async def planner(lab: Lab, small: str | None) -> Checks:
    checks = []
    for case in load("routing.json"):
        plan = await make_plan(lab.run(small=small), case["question"])
        checks.append((case["question"], not plan.fallback and plan.agents == set(case["agents"])))
    return checks


async def follow_ups(lab: Lab, small: str | None) -> Checks:
    checks = []
    for case in load("chat_routing.json"):
        recent = [
            ChatTurn(
                session_id="old",
                run_id="eval",
                asked_at=NOW,
                made_up=True,
                question=question,
                **{case["answered_by"]: "An answer."},
            )
            for question in case["earlier"]
        ]
        plan = await make_plan(lab.run(small=small), case["question"], ChatContext(recent=recent))
        chosen = plan.agents if len(plan.agents) == 1 else plan.agents - {"chat"}
        checks.append((case["question"], not plan.fallback and chosen == set(case["agents"])))
    return checks


async def meetings(lab: Lab, small: str | None) -> Checks:
    checks = []
    for number, case in enumerate(EASY["meetings"]):
        mail = email(number, {"body": f"Hi Om,\n\n{case['body']}\n\nBest,\nTom"})
        found = await find_meetings(lab.run(small=small), mail)
        picked = [n for n, t in enumerate(times_in(mail, NOW), 1) if t in found.times]
        checks.append((f"{case['body']} {picked}", found.checked and picked == case["want"]))
    return checks


async def alike(lab: Lab, small: str | None) -> Checks:
    checks = []
    for case in load("feedback.json")["sorting"]:
        emails = [email(number, mail) for number, mail in enumerate(case["mails"])]
        marks = [feedback(n, mark) for n, mark in enumerate(case["corrections"])]
        result = await lab.sorted(f"feedback {case['name']}", emails)
        found = {item.email_id for item in result.items if item.category in IMPORTANT}
        same = await find_alike(lab.run(emails, small), marks, emails, result.doubtful)
        found |= {i for i, verdict in same.items() if verdict is Verdict.IMPORTANT}
        found -= {i for i, verdict in same.items() if verdict is Verdict.NOT_IMPORTANT}
        for mail, sent in zip(case["mails"], emails, strict=True):
            checks.append(
                (f"{case['name']}: {sent.subject}", (sent.id in found) == mail["important"])
            )
    return checks


async def relevance(lab: Lab, small: str | None) -> Checks:
    checks = []
    for case in load("memory.json")["sorting"]:
        emails = [email(number, mail) for number, mail in enumerate(case["mails"])]
        notes = notes_of(case)
        result = await lab.sorted(f"memory {case['name']}", emails, for_sorting(notes, emails))
        found = {item.email_id for item in result.items if item.category in IMPORTANT}
        important = [mail for mail in emails if mail.id in found]
        found -= await find_unconcerned(lab.run(emails, small), notes, important, result.doubtful)
        for mail, sent in zip(case["mails"], emails, strict=True):
            checks.append(
                (f"{case['name']}: {sent.subject}", (sent.id in found) == mail["important"])
            )
    return checks


def headline(title: str, number: int = 0) -> Headline:
    return Headline(
        id=str(number),
        title=title,
        source="Made-up News",
        url="https://news.example/a",
        published_at=NOW - timedelta(hours=number + 1),
    )


async def headlines(lab: Lab, small: str | None) -> Checks:
    listed = [headline(title, number) for number, title in enumerate(EASY["headlines"])]
    checks = []
    for case in EASY["picks"]:
        run = lab.run(small=small)
        with run_context(run.run_id):
            choice = await news._choose(run, case["ask"], listed, "")
        picked = set(choice.headlines) | set(choice.summarize) if choice else {0}
        want = set(case["want"])
        ok = want <= picked <= want | set(case.get("fine", []))
        checks.append((f"{case['ask']} {sorted(picked)}", ok))
    return checks


async def summaries(lab: Lab, small: str | None) -> Checks:
    """Not one of the easy agents: tried here to see if it could be. One check for each fact."""
    checks = []
    for case in EASY["articles"]:
        run = lab.run()
        article = Article(headline=headline(case["title"]), text=case["text"], maybe_partial=False)
        settings = lab.settings.model_copy(update={"model": small or lab.settings.model})
        try:
            result = await news.summarize_article(
                article, run_id=run.run_id, settings=settings, audit=run.audit, board=run.board
            )
        except news.NewsOutputError:
            checks += [(f"{case['title']}: no summary", False)] * (len(case["facts"]) + 1)
            continue
        text = "\n".join([result.summary, *result.points])
        checks += [
            (f"{case['title']}: {fact}", bool(re.search(fact, text, re.IGNORECASE)))
            for fact in case["facts"]
        ]
        clean = news.NUMBER_NOTE not in result.notes and case.get("never", "\n\n") not in text
        checks.append((f"{case['title']}: nothing made up", clean))
        print(f"--- {case['title']}\n{text}")
    return checks


TASKS: dict[str, Callable[[Lab, str | None], Awaitable[Checks]]] = {
    "planner": planner,
    "follow_ups": follow_ups,
    "meetings": meetings,
    "alike": alike,
    "relevance": relevance,
    "headlines": headlines,
    "summaries": summaries,
}
CANDIDATES = model_choice.EASY | {"alike", "relevance"}
"""Also the agents that the app does not give to a small model, to see if that is still right."""
AGENTS = {"follow_ups": "planner", "headlines": "news", "summaries": "news"}


def model_time(lab: Lab, agent: str, since: int) -> dict[str, Any]:
    """Of the calls that this agent made in the runs since then."""
    from harness.storage import HistoryRepository

    history = HistoryRepository(lab.database)
    spans = [
        span
        for run_id in lab.run_ids[since:]
        for span in history.run_spans(run_id)
        if span.kind == "model" and span.agent == agent
    ]
    seconds = [span.seconds - (span.waited_s or 0) for span in spans]
    calls: defaultdict[str, int] = defaultdict(int)
    for span in spans:
        calls[span.name] += 1
    return {
        "calls": dict(calls),
        "median_s": round(statistics.median(seconds), 2) if seconds else None,
        "total_s": round(sum(seconds), 1),
    }


def ollama(settings: LlmSettings, path: str, body: dict[str, Any] | None = None) -> Any:
    data = json.dumps(body).encode() if body else None
    url = settings.api_base.rstrip("/") + path
    with urllib.request.urlopen(url, data, timeout=300) as response:  # noqa: S310
        return json.loads(response.read() or b"{}")


def loaded(settings: LlmSettings) -> list[dict[str, Any]]:
    return [
        {
            "model": model["name"],
            "gb": round(model["size"] / 1e9, 1),
            "on_card": round(model["size_vram"] / model["size"], 2),
        }
        for model in ollama(settings, "/api/ps").get("models", [])
    ]


def unload(settings: LlmSettings) -> None:
    for model in ollama(settings, "/api/ps").get("models", []):
        ollama(settings, "/api/generate", {"model": model["name"], "keep_alive": 0})
    for _ in range(30):
        if not loaded(settings):
            break
        time.sleep(1)
    time.sleep(1)


def graphics_mb() -> int | None:
    try:
        command = ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=10)  # noqa: S603
        return int(done.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


async def quality(lab: Lab, small: str | None) -> dict[str, Any]:
    results = {}
    for name, task in TASKS.items():
        # Loaded before the clock starts, and warm for the first call.
        ollama(
            lab.settings,
            "/api/generate",
            {
                "model": (small or lab.settings.model).removeprefix("ollama_chat/"),
                "options": {"num_ctx": lab.settings.num_ctx},
            },
        )
        since = len(lab.run_ids)
        checks = await task(lab, small)
        spent = model_time(lab, AGENTS.get(name, name), since)
        right = sum(ok for _, ok in checks)
        results[name] = {"right": right, "of": len(checks), **spent}
        for what, ok in checks:
            if not ok:
                print(f"WRONG {name}: {what}".encode("ascii", "replace").decode())
        print(f"{small or 'main model':28} {name:11} {right} of {len(checks)}  {spent}", flush=True)
    return results


async def question(lab: Lab, small: str | None, text: str) -> None:
    mails = [mail for case in load("memory.json")["sorting"][:4] for mail in case["mails"]]
    run = lab.run([email(number, mail) for number, mail in enumerate(mails)], small)
    plan = await make_plan(run, text)
    await answer_question(run, plan.steps[0].question if plan.steps else text)


async def refresh(lab: Lab, small: str | None, number: int) -> None:
    """What the home page does with new mail: sort it, compare it with marks and notes, and look for meetings."""
    marked, noted = load("feedback.json")["sorting"][number], load("memory.json")["sorting"][number]
    texts = [*marked["mails"], *noted["mails"], *EASY["meetings"][number * 4 : number * 4 + 4]]
    emails = [email(n, mail) for n, mail in enumerate(texts)]
    notes = notes_of(noted)
    result = await sort_mail(lab.run(emails, small), 2, for_sorting(notes, emails))
    marks = [feedback(n, mark) for n, mark in enumerate(marked["corrections"])]
    await find_alike(lab.run(emails, small), marks, emails, result.doubtful)
    found = {item.email_id for item in result.items if item.category in IMPORTANT}
    important = [mail for mail in emails if mail.id in found]
    await find_unconcerned(lab.run(emails, small), notes, important, result.doubtful)
    for mail in emails:
        await find_meetings(lab.run(small=small), mail)


async def speed(lab: Lab, small: str | None) -> dict[str, Any]:
    async def timed(work: Awaitable[None]) -> float:
        started = time.perf_counter()
        await work
        return round(time.perf_counter() - started, 2)

    results: dict[str, Any] = {}
    for name, works in {
        "question": [lambda text=text: question(lab, small, text) for text in QUESTIONS],
        "refresh": [lambda n=n: refresh(lab, small, n) for n in range(3)],
    }.items():
        cold = []
        for work in works:
            unload(lab.settings)
            cold.append(await timed(work()))
        results[f"{name}_loaded_after"] = loaded(lab.settings)
        results[f"{name}_graphics_mb"] = graphics_mb()
        warm = [await timed(work()) for work in works * 3]
        results[f"{name}_cold_s"], results[f"{name}_warm_s"] = cold, warm
        print(
            f"{small or 'main model':28} {name}: cold {statistics.median(cold)} s,"
            f" warm {statistics.median(warm)} s, {results[f'{name}_loaded_after']}",
            flush=True,
        )
    return results


async def measure(lab: Lab, arguments: argparse.Namespace) -> dict[str, Any]:
    results: dict[str, Any] = {"main": lab.settings.model, "models": {}}
    await speed_warm_up(lab)
    for small in [None, *arguments.small]:
        entry = results["models"][small or "main model"] = {}
        if not arguments.speed:
            chosen, model_choice.EASY = model_choice.EASY, CANDIDATES
            try:
                entry["quality"] = await quality(lab, small)
            finally:
                model_choice.EASY = chosen
        if not arguments.quality:
            entry["speed"] = await speed(lab, small)
        if arguments.out:
            arguments.out.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    return results


async def speed_warm_up(lab: Lab) -> None:
    """The first call imports LiteLLM, which takes seconds and is no part of the comparison."""
    await make_plan(lab.run(), "Hello")


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare a small model for the easy work.")
    parser.add_argument("--small", nargs="*", default=[], help="such as ollama_chat/bonsai-2:4b")
    parser.add_argument("--quality", action="store_true", help="only the answers")
    parser.add_argument("--speed", action="store_true", help="only the whole flows")
    parser.add_argument("--out", type=Path, help="a JSON file for the results")
    arguments = parser.parse_args()
    load_env()
    settings = LlmSettings.from_env()
    arguments.small = arguments.small or [m for m in [settings.small_model] if m]
    if not arguments.small:
        print("Name a small model with --small, or set HARNESS_SMALL_MODEL")
        return 2
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:  # not the database of the user
        lab = Lab(Database(Path(folder) / "harness.db"), settings)
        asyncio.run(measure(lab, arguments))
    return 0


if __name__ == "__main__":
    sys.exit(main())
