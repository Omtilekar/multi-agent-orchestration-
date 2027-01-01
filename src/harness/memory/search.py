"""The search index: finds passages of mail, Slack and notes that fit a question by meaning and by words (ADR 0025).

It holds no text. What it finds is read again from where it came from.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from array import array
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import batched
from math import log
from threading import RLock

from harness.memory.chat import Embedder, similarity, unit
from harness.memory.library import Shelf
from harness.schemas.search import (
    Document,
    FoundPassage,
    FoundPassages,
    IndexedDocument,
    IndexedPassage,
    PassageKey,
    SearchSource,
)
from harness.storage import Database, SearchRepository, SettingsRepository

logger = logging.getLogger(__name__)

DAY_CHOICES = (30, 90, 365)
DAYS = "search_days"
"""The name of the setting. Without it, search is off."""
_KEY = "search_key"
_VERSION = 1
"""Raise it when passages are cut or marked in another way: then everything is indexed again."""

MAX_FOUND = 5
"""The right one is nearly always among the first three, and more texts make a small model mix things up."""
MAX_PER_DOCUMENT = 2
MAX_NOTES = 2
"""That help to find more."""
MIN_SIMILARITY = 0.55
"""Low, because the agent says itself if nothing fits. A limit of 0.6 lost right passages (evals/search.py)."""
MIN_NOTE_SIMILARITY = 0.6
"""Of a note that helps to find more. A wrong one would lead the search astray."""
MIN_WORDS = 0.6
"""Of the weight of the words in the question. So much is enough without a similar meaning."""
WORD_SHARE = 0.1
"""What equal words add to the similarity, if all of them are there."""
_BATCH = 16
"""Passages per call of the model, so that an agent that waits for its turn does not wait long."""

# nomic-embed-text was trained with these.
_AS_DOCUMENT, _AS_QUERY = "search_document: ", "search_query: "

_COMMON = frozenset(
    [
        "a",
        "about",
        "after",
        "again",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "been",
        "before",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "get",
        "had",
        "has",
        "have",
        "he",
        "her",
        "him",
        "his",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "last",
        "me",
        "mail",
        "email",
        "message",
        "messages",
        "my",
        "no",
        "not",
        "of",
        "on",
        "one",
        "or",
        "our",
        "say",
        "said",
        "says",
        "she",
        "should",
        "slack",
        "so",
        "some",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "they",
        "this",
        "to",
        "up",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "would",
        "write",
        "wrote",
        "you",
        "your",
    ]
)


class SearchOffError(Exception):
    """Search was switched off, or a source was disconnected, while the index was being made."""


@dataclass
class Progress:
    """Of one update."""

    source: SearchSource | None = None
    done: int = 0
    total: int = 0
    problems: dict[SearchSource, Exception] = field(default_factory=dict)
    """Sources that could not be read. The others are up to date."""


@dataclass(frozen=True)
class _Scored:
    key: PassageKey
    score: float
    sure: bool
    """So alike that a note may help to find more."""


class SearchIndex:
    def __init__(self, database: Database, embedder: Embedder) -> None:
        self._database = database
        self._index = SearchRepository(database)
        self._settings = SettingsRepository(database)
        self._embedder = embedder
        self._prefix = f"{_VERSION}:{embedder.model}:"
        self._lock = RLock()
        self._changes = 0
        """Counts what makes an update that is on its way pointless."""

    @property
    def days(self) -> int:
        """Of mail and Slack. 0 is off."""
        saved = self._settings.get(DAYS) or ""
        return int(saved) if saved.isdecimal() and int(saved) in DAY_CHOICES else 0

    def turn_on(self, days: int) -> None:
        if days not in DAY_CHOICES:
            raise ValueError("not one of the choices")
        with self._lock:
            self._changes += 1
            self._settings.set(DAYS, str(days))

    def turn_off(self) -> None:
        """Everything that was indexed is gone, too. The numbers stay in the file until it is rebuilt."""
        with self._lock:
            self._changes += 1
            self._settings.delete(DAYS)
            self._settings.delete(_KEY)
            self._index.delete_all()
        self._database.compact()

    def forget(self, source: SearchSource) -> None:
        """Its account is disconnected."""
        with self._lock:
            self._changes += 1
            self._index.delete_source(source)

    def counts(self) -> dict[SearchSource, int]:
        return self._index.counts()

    # ------------------------------------------------------------ update

    async def update(
        self,
        shelves: Sequence[Shelf],
        now: datetime,
        before: Callable[[SearchSource], Awaitable[None]] | None = None,
        progress: Progress | None = None,
    ) -> Progress:
        """Add what is new, and remove what is gone or too old. What was added stays if a later part fails, so the next
        update goes on from there. Raises `ModelCallError` if the model does not answer. `before` can wait for a source."""
        progress = progress or Progress()
        with self._lock:
            changes, days = self._changes, self.days
        if not days:
            raise SearchOffError
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        since = midnight - timedelta(days=days - 1)
        for shelf in shelves:
            progress.source, progress.done, progress.total = shelf.source, 0, 0
            if before:
                await before(shelf.source)
            try:
                self._sweep(shelf.source, None, since, changes)
                known = self._known(shelf.source)
                listing = shelf.look(since, known)
                self._sweep(shelf.source, listing.there, since, changes)
                progress.total = listing.count
                for some in batched(listing.new, _BATCH):
                    changed = [d for d in some if known.get(d.id) != self._fingerprint(d)]
                    await self._add(changed, changes)
                    progress.done += len(some)
            except Exception as error:
                if _is_from(error, "harness.connectors"):
                    logger.warning("not indexed: %s, %s", shelf.source, type(error).__name__)
                    progress.problems[shelf.source] = error
                else:
                    raise
        progress.source = None
        return progress

    def _known(self, source: SearchSource) -> dict[str, str]:
        """Without those that another model or version has indexed."""
        return {
            own_id: fingerprint
            for own_id, fingerprint in self._index.fingerprints(source).items()
            if fingerprint.startswith(self._prefix)
        }

    def _sweep(
        self, source: SearchSource, there: frozenset[str] | None, since: datetime, changes: int
    ) -> None:
        with self._writing(changes):
            if there is None:
                self._index.delete_before(since)
            else:
                self._index.delete(source, self._index.fingerprints(source).keys() - there)

    async def _add(self, documents: Sequence[Document], changes: int) -> None:
        texts = [_AS_DOCUMENT + text for document in documents for text in _with_head(document)]
        vectors: list[bytes] = []
        for some in batched(texts, _BATCH):
            made = await self._embedder.embed(some)
            vectors += [unit(vector).tobytes() for vector in made]
        rest = iter(vectors)
        with self._writing(changes):
            key = self._key()
            indexed = [
                IndexedDocument(
                    source=document.source,
                    id=document.id,
                    happened_at=document.happened_at,
                    fingerprint=self._fingerprint(document),
                    passages=[
                        IndexedPassage(vector=next(rest), words=_marks(text, key).tobytes())
                        for text in _with_head(document)
                    ],
                )
                for document in documents
            ]
            if indexed:
                self._index.save(indexed)

    @contextmanager
    def _writing(self, changes: int) -> Iterator[None]:
        """Nothing may be written once search was switched off, so that has to wait for the block, or the other way round."""
        with self._lock:
            if changes != self._changes:
                raise SearchOffError
            yield

    def _fingerprint(self, document: Document) -> str:
        """With the key, so that a short message cannot be guessed from it."""
        said = "\0".join(
            [document.happened_at.isoformat(), document.title, document.author, *document.pieces]
        )
        digest = hashlib.blake2b(said.encode(), key=self._key(), digest_size=16)
        return f"{self._prefix}{digest.hexdigest()}"

    def _key(self) -> bytes:
        """New for each index."""
        with self._lock:
            saved = self._settings.get(_KEY)
            if not saved:
                saved = secrets.token_hex(32)
                self._settings.set(_KEY, saved)
            return bytes.fromhex(saved)

    # ------------------------------------------------------------ find

    async def find(
        self, question: str, shelves: Sequence[Shelf], limit: int = MAX_FOUND
    ) -> FoundPassages:
        """The passages that fit best, read again from where they came from. Raises the error of a source if there is
        nothing else to show, and `ModelCallError` if the model does not answer."""
        by_source = {shelf.source: shelf for shelf in shelves}
        rows = self._index.passages(by_source, self._prefix)
        if not rows:
            return FoundPassages(passages=[])
        weights = _weights(rows)
        scored = await self._score(question, rows, weights)
        notes = [i.key for i in scored if i.key.source is SearchSource.NOTE and i.sure][:MAX_NOTES]
        if notes:  # "Maria is my landlord" says who wrote the mail about the rent
            known = by_source[SearchSource.NOTE].load([key.document_id for key in notes])
            for note in known:
                more = await self._score(f"{question}\n{note.pieces[0]}", rows, weights)
                scored = _best_of(
                    scored, [m for m in more if m.key.source is not SearchSource.NOTE]
                )
        chosen: list[PassageKey] = []
        per_document: Counter[tuple[str, str]] = Counter()
        for item in scored:
            own = (item.key.source, item.key.document_id)
            if len(chosen) < limit and per_document[own] < MAX_PER_DOCUMENT:
                per_document[own] += 1
                chosen.append(item.key)
        return self._read_again(chosen, by_source)

    async def _score(
        self,
        question: str,
        rows: Sequence[tuple[PassageKey, IndexedPassage]],
        weights: Callable[[int], float],
    ) -> list[_Scored]:
        """Those that fit at all, the best first."""
        [vector] = await self._embedder.embed([_AS_QUERY + question])
        wanted = unit(vector)
        marks = {mark: weights(mark) for mark in _marks(question, self._key())}
        weight = sum(marks.values())
        found = []
        for key, passage in rows:
            there = array("I")
            there.frombytes(passage.words)
            same = sum(marks[mark] for mark in marks.keys() & set(there)) / weight if weight else 0
            alike = similarity(wanted, passage.vector)
            if alike >= MIN_SIMILARITY or same >= MIN_WORDS:
                sure = alike >= MIN_NOTE_SIMILARITY or same >= MIN_WORDS
                found.append(_Scored(key, alike + WORD_SHARE * same, sure))
        return sorted(found, key=lambda item: item.score, reverse=True)

    def _read_again(
        self, keys: Sequence[PassageKey], shelves: dict[SearchSource, Shelf]
    ) -> FoundPassages:
        documents: dict[tuple[str, str], Document] = {}
        problems: list[Exception] = []
        for source, shelf in shelves.items():
            ids = list(dict.fromkeys(key.document_id for key in keys if key.source is source))
            if not ids:
                continue
            try:
                found = {document.id: document for document in shelf.load(ids)}
            except Exception as error:
                if not _is_from(error, "harness.connectors"):
                    raise
                problems.append(error)
                continue
            documents |= {(source, own_id): document for own_id, document in found.items()}
            self._index.delete(source, set(ids) - found.keys())
        passages = [
            FoundPassage(
                source=document.source,
                document_id=document.id,
                title=document.title,
                author=document.author,
                happened_at=document.happened_at,
                text=document.pieces[key.number],
                email=document.email,
            )
            for key in keys
            if (document := documents.get((key.source, key.document_id)))
            and key.number < len(document.pieces)  # it may have changed since
        ]
        if problems and not passages:
            raise problems[0]
        return FoundPassages(
            passages=passages, problems=[type(problem).__name__ for problem in problems]
        )


def _is_from(error: Exception, package: str) -> bool:
    """Whether it is one of the errors of our own connectors, such as no internet."""
    return type(error).__module__.startswith(package)


def _with_head(document: Document) -> list[str]:
    """Each passage with what it belongs to, because "Yes, that works" alone says nothing."""
    head = f"From: {document.author}\nSubject: " if document.author else ""
    return [f"{head}{document.title}\n\n{piece}" for piece in document.pieces]


def _best_of(one: Sequence[_Scored], other: Sequence[_Scored]) -> list[_Scored]:
    best: dict[tuple[str, str, int], _Scored] = {}
    for item in (*one, *other):
        own = (item.key.source, item.key.document_id, item.key.number)
        if own not in best or best[own].score < item.score:
            best[own] = item
    return sorted(best.values(), key=lambda item: item.score, reverse=True)


def _marks(text: str, key: bytes) -> array[int]:
    """One number per word that says something. Without the key, nobody can tell which word it was."""
    words = {word for word in re.findall(r"\w+", text.casefold()) if len(word) > 1} - _COMMON
    return array(
        "I",
        sorted(
            int.from_bytes(hashlib.blake2b(word.encode(), key=key, digest_size=4).digest())
            for word in words
        ),
    )


def _weights(rows: Sequence[tuple[PassageKey, IndexedPassage]]) -> Callable[[int], float]:
    """Rare words weigh more."""
    counts: Counter[int] = Counter()
    for _, passage in rows:
        there = array("I")
        there.frombytes(passage.words)
        counts.update(there)
    return lambda mark: log(1 + len(rows) / (1 + counts[mark]))
