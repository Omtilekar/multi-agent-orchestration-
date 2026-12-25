"""Finds the earlier chat turns that a question may refer to: the last ones, and older ones that resemble it."""

from __future__ import annotations

import re
from array import array
from collections.abc import Sequence
from math import sqrt, sumprod
from typing import Protocol
from uuid import uuid4

from harness.llm import ModelCallError, run_context
from harness.schemas import ChatContext, ChatTurn
from harness.storage import ChatRepository

MAX_RECENT = 4
MAX_FROM_LAST_CHAT = 2
MAX_RECALLED = 3
MIN_SIMILARITY = 0.6
MAX_EMBEDDED_CHARS = 2000
MAX_NEW_VECTORS = 32
"""Per question. More than one is missing only if the embedding model was missing or changed."""
MAX_SHORT_QUESTION = 3

# nomic-embed-text was trained with these.
_AS_DOCUMENT, _AS_QUERY = "search_document: ", "search_query: "

_POINTS_BACK = re.compile(
    r"\b(?:he|him|his|she|her|hers|they|them|their|it|its|this|that|these|those|one|ones|more|else|"
    r"again|same|others?|first|second|third|both|earlier|before)\b"
    r"|^(?:and|but|or|so|also|why|(?:what|how) about)\b",
    re.IGNORECASE,
)


class Embedder(Protocol):
    """In the harness this is `harness.llm.LocalEmbedder`."""

    model: str

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


_TIME = re.compile(
    r"\b(?:this|that|these|before) (?:week|weekend|month|year|morning|afternoon|evening|noon)\b",
    re.IGNORECASE,
)


def refers_back(question: str) -> bool:
    """Whether the question may need the one before it: "And when is it due?", "Why?"."""
    question = _TIME.sub("", question)
    return len(question.split()) <= MAX_SHORT_QUESTION or bool(_POINTS_BACK.search(question))


class ChatMemory:
    """For one chat. `made_up` keeps the chats about the made-up inbox apart from the real ones."""

    def __init__(self, chats: ChatRepository, embedder: Embedder, *, made_up: bool) -> None:
        self._chats = chats
        self._embedder = embedder
        self.made_up = made_up
        self.session_id = uuid4().hex
        self.failure: ModelCallError | None = None
        """Why the last question could not be compared with older chats."""

    async def context(self, run_id: str, question: str) -> ChatContext:
        recent = self._chats.of_session(self.session_id, MAX_RECENT)
        if not recent and refers_back(question):
            recent = self._chats.before_session(
                self.session_id, made_up=self.made_up, limit=MAX_FROM_LAST_CHAT
            )
        self.failure = None
        try:
            with run_context(run_id):
                recalled = await self._recall(question, recent)
        except ModelCallError as error:  # the last turns still help
            self.failure, recalled = error, []
        return ChatContext(recent=recent, recalled=recalled)

    def save(self, turn: ChatTurn) -> None:
        """Its vector is made with the next question, so that the user does not wait for it now."""
        self._chats.add(turn)

    def forget(self) -> int:
        """Delete every saved chat of this kind. The text is gone from the file after `compact`."""
        return self._chats.delete_all(made_up=self.made_up)

    async def _recall(self, question: str, recent: list[ChatTurn]) -> list[ChatTurn]:
        model = self._embedder.model
        new = self._chats.without_vector(model, made_up=self.made_up, limit=MAX_NEW_VECTORS)
        stored = self._chats.vectors(model, made_up=self.made_up)
        known = {turn.id for turn in recent}
        if not new and not stored.keys() - known:
            return []
        query = question
        if recent and refers_back(question):
            query = f"{recent[-1].question}\n{question}"
        vectors = await self._embedder.embed([_AS_QUERY + query, *map(_as_document, new)])
        wanted, *made = [_unit(vector) for vector in vectors]
        added = {turn.id: vector.tobytes() for turn, vector in zip(new, made, strict=True)}
        if added:
            self._chats.save_vectors(model, added)
        scores = {
            turn_id: _similarity(wanted, vector)
            for turn_id, vector in (stored | added).items()
            if turn_id not in known
        }
        best = sorted(scores, key=lambda turn_id: scores[turn_id], reverse=True)[:MAX_RECALLED]
        return self._chats.get([turn_id for turn_id in best if scores[turn_id] >= MIN_SIMILARITY])


def _as_document(turn: ChatTurn) -> str:
    parts = [turn.question, turn.email, turn.slack, turn.news, turn.chat]
    return (_AS_DOCUMENT + "\n".join(part for part in parts if part))[:MAX_EMBEDDED_CHARS]


def _unit(vector: Sequence[float]) -> array[float]:
    length = sqrt(sumprod(vector, vector)) or 1.0
    return array("f", [value / length for value in vector])


def _similarity(one: array[float], stored: bytes) -> float:
    """The cosine, from -1 to 1. Vectors of another length cannot be compared."""
    other = array("f")
    if len(stored) != len(one) * one.itemsize:
        return -1.0
    other.frombytes(stored)
    return sumprod(one, other)
