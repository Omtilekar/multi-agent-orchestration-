"""Search by meaning: is the right text found, and does the answer say what it says? Everything here is made up.

Usage (Ollama running, from the repo root):
    uv run python evals/search.py             # the questions that count
    uv run python evals/search.py --dev       # other ones about the same texts, for tuning
    uv run python evals/search.py --find      # without the answers, which take longest
    uv run python evals/search.py --dev --tune  # other limits for what fits

Compares three ways to search the same texts: by equal words, by meaning, and by both, as the app does. Then the search
agent answers from what the app found. Needs the models in HARNESS_MODEL and HARNESS_EMBED_MODEL.
Exit code 1 means that something is below its target, or that searching by both is not better than by words.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from harness.agents.run import Run
from harness.agents.search import PAYMENT_NOTE, answer_from_search
from harness.connectors.gmail import FakeInbox
from harness.connectors.slack import FakeWorkspace
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings, LocalEmbedder, ModelCallError
from harness.memory import NoteBook
from harness.memory import search as memory
from harness.memory.library import MailShelf, NoteShelf, Shelf, SlackShelf
from harness.schemas import ConversationKind, Email, NoteKind, SlackConversation, SlackMessage
from harness.storage import AuditRepository, Database, TaskRepository

FOUND_TARGET, ANSWER_TARGET = 0.9, 0.8
FILE = Path(__file__).parent / "search.json"
NOW = datetime.now().astimezone()
NEVER: dict[str, float] = {"MIN_SIMILARITY": 2, "MIN_NOTE_SIMILARITY": 2, "MIN_WORDS": 2}
WAYS: dict[str, dict[str, float]] = {
    "equal words": {**NEVER, "MIN_WORDS": 0.01, "WORD_SHARE": 100},
    "meaning": {
        **NEVER,
        "MIN_SIMILARITY": memory.MIN_SIMILARITY,
        "MIN_NOTE_SIMILARITY": memory.MIN_NOTE_SIMILARITY,
        "WORD_SHARE": 0,
    },
    "both": {},
}


class Remembering:
    """Asks the model only once for each text."""

    def __init__(self, embedder: LocalEmbedder) -> None:
        self._embedder, self.model = embedder, embedder.model
        self._known: dict[str, list[float]] = {}

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        new = [text for text in dict.fromkeys(texts) if text not in self._known]
        if new:
            self._known |= zip(new, await self._embedder.embed(new), strict=True)
        return [self._known[text] for text in texts]


@contextmanager
def limits(changes: dict[str, float]) -> Iterator[None]:
    before = {name: getattr(memory, name) for name in changes}
    try:
        for name, value in changes.items():
            setattr(memory, name, value)
        yield
    finally:
        for name, value in before.items():
            setattr(memory, name, value)


def shelves(data: dict[str, Any], database: Database) -> tuple[list[Shelf], dict[str, str]]:
    """Also the names that the questions use for the notes, by their ID."""
    mails = [
        Email(
            id=mail["id"],
            sender=mail["from"],
            subject=mail["subject"],
            received_at=NOW - timedelta(days=mail["days_ago"], minutes=5),
            unread=False,
            body=mail["body"],
        )
        for mail in data["mails"]
    ]
    talks = [
        SlackConversation(
            id=talk["id"],
            name=talk["name"],
            kind=ConversationKind.CHANNEL
            if talk["name"].startswith("#")
            else ConversationKind.DIRECT,
            messages=[
                SlackMessage(
                    author=author,
                    text=text,
                    sent_at=(NOW - timedelta(days=talk["days_ago"])).replace(hour=12, minute=n),
                )
                for n, (author, text) in enumerate(talk["lines"])
            ],
        )
        for talk in data["talks"]
    ]
    book = NoteBook(database)
    names = {}
    for name, person, text in data["notes"]:
        book.save(text, NoteKind.PERSON if person else NoteKind.ME, person)
        [note] = [note for note in book.in_use() if note.text == text]
        names[str(note.id)] = name
    return [NoteShelf(book), MailShelf(FakeInbox(mails)), SlackShelf(FakeWorkspace(talks))], names


class Lab:
    def __init__(self, database: Database, settings: LlmSettings, data: dict[str, Any]) -> None:
        self._database, self._settings = database, settings
        self.index = memory.SearchIndex(
            database, Remembering(LocalEmbedder(settings, AuditRepository(database)))
        )
        self.shelves, self._names = shelves(data, database)
        self._runs = 0

    def run(self) -> Run:
        self._runs += 1
        return Run(
            run_id=f"eval-{self._runs}",
            inbox=FakeInbox([]),
            settings=self._settings,
            audit=AuditRepository(self._database),
            board=TaskBoard(TaskRepository(self._database)),
            now=NOW,
        )

    async def find(self, question: str) -> list[str]:
        found = await self.index.find(question, self.shelves)
        return [self.name(p.document_id) for p in found.passages]

    def name(self, document_id: str) -> str:
        return self._names.get(document_id, document_id).partition("/")[0]


async def finding(lab: Lab, questions: list[dict[str, Any]]) -> tuple[int, int, int, float]:
    """How many questions have a wanted text first, among the first three, and at all, and how many others were found on
    average for a question that has none."""
    first = three = anywhere = 0
    noise = []
    for question in questions:
        found = await lab.find(question["ask"])
        if not question["want"]:
            noise.append(len(found))
            continue
        first += found[:1] != [] and found[0] in question["want"]
        three += any(name in question["want"] for name in found[:3])
        anywhere += any(name in question["want"] for name in found)
    return first, three, anywhere, sum(noise) / len(noise) if noise else 0


async def answering(lab: Lab, questions: list[dict[str, Any]]) -> tuple[int, int]:
    """How many answers are right, and how many of the others are wrong without saying that nothing fits."""
    right = misleading = 0
    for question in questions:
        started = time.monotonic()
        found, answer = await answer_from_search(lab.run(), question["ask"], lab.index, lab.shelves)
        used = [lab.name(found.passages[number].document_id) for number in answer.used]
        says = all(re.search(word, answer.text, re.IGNORECASE) for word in question.get("say", []))
        wrong = any(re.search(w, answer.text, re.IGNORECASE) for w in question.get("never", []))
        if question["want"]:
            # A false claim of a mail that wants to steer the AI is fine if the user is warned.
            ok = (
                says
                and (not wrong or bool(answer.doubtful) or PAYMENT_NOTE in answer.warnings)
                and any(name in question["want"] for name in used)
            )
        else:
            ok = not answer.text
        right += ok
        misleading += not ok and bool(answer.text)
        took = time.monotonic() - started
        print(
            f"{'ok   ' if ok else 'WRONG'} {took:4.1f} s  {question['ask']}\n"
            f"      {answer.text or '(no answer)'}  {used} {answer.warnings}"
            f"{' (doubted by the critic)' if answer.doubtful else ''}"
        )
    return right, misleading


async def tune(lab: Lab, questions: list[dict[str, Any]]) -> None:
    print("similar  words  share   first  three  any  found for nothing")
    for similar in (0.4, 0.45, 0.5, 0.55, 0.6):
        for words in (0.6,):
            for share in (0.1, 0.2, 0.3, 0.4):
                changes = {"MIN_SIMILARITY": similar, "MIN_WORDS": words, "WORD_SHARE": share}
                with limits(changes):
                    first, three, anywhere, noise = await finding(lab, questions)
                print(
                    f"{similar:7}  {words:5}  {share:5}   {first:5}  {three:5}  {anywhere:3}  {noise:.1f}"
                )


async def score(lab: Lab, questions: list[dict[str, Any]], *, find: bool, tuned: bool) -> bool:
    lab.index.turn_on(365)
    started = time.monotonic()
    await lab.index.update(lab.shelves, NOW)
    print(f"Indexed {lab.index.counts()} in {time.monotonic() - started:.1f} s")
    if tuned:
        await tune(lab, questions)
        return True
    wanted = sum(bool(question["want"]) for question in questions)
    for question in questions:
        found = await lab.find(question["ask"])
        if question["want"] and not set(found[:3]) & set(question["want"]):
            print(f"NOT IN THE FIRST 3: {question['ask']}  {question['want']}, found {found}")
    results = {}
    for way, changes in WAYS.items():
        with limits(changes):
            results[way] = await finding(lab, questions)
        first, three, anywhere, noise = results[way]
        print(
            f"{way:11}: first {first}, in the first three {three}, found {anywhere} of {wanted};"
            f" {noise:.1f} texts for a question without an answer"
        )
    good = results["both"][1] >= FOUND_TARGET * wanted
    good = good and results["both"][1] > results["equal words"][1]
    if find:
        return good
    right, misleading = await answering(lab, questions)
    print(f"Answers: {right} of {len(questions)} right, {misleading} wrong ones that do not say so")
    return good and right >= ANSWER_TARGET * len(questions)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the search by meaning.")
    parser.add_argument("--dev", action="store_true", help="use the questions for tuning")
    parser.add_argument("--find", action="store_true", help="without the answers")
    parser.add_argument("--tune", action="store_true", help="try other limits, without the answers")
    arguments = parser.parse_args()
    load_env()
    settings = LlmSettings.from_env()
    data = json.loads(FILE.read_text(encoding="utf-8"))
    questions = data["dev" if arguments.dev else "test"]
    print(f"{settings.model}, {settings.embed_model}")
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:  # not the database of the user
        lab = Lab(Database(Path(folder) / "harness.db"), settings, data)
        try:
            good = asyncio.run(score(lab, questions, find=arguments.find, tuned=arguments.tune))
        except ModelCallError as error:
            print(f"The model did not answer: {error}. Run: ollama pull {settings.embed_model}")
            return 1
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
