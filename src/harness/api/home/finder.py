"""The search of the home page: keeps the index up to date in the background, and holds the last question in memory."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from harness.agents.search import answer_from_search
from harness.llm import run_context
from harness.memory.library import Shelf, Shelves
from harness.memory.search import Progress, SearchIndex, SearchOffError
from harness.schemas import Card
from harness.schemas.search import FoundPassages, SearchAnswer, SearchSource

if TYPE_CHECKING:
    from harness.api.home.desk import Desk, Slot

logger = logging.getLogger(__name__)

CARDS = {SearchSource.MAIL: Card.MAILS, SearchSource.SLACK: Card.SLACK}
_MAX_WAIT_S = 300


@dataclass
class Search:
    question: str = field(repr=False)
    answer: Slot[SearchAnswer]
    found: FoundPassages | None = field(default=None, repr=False)
    """There before the answer is."""


class Finder:
    def __init__(
        self, desk: Desk, index: SearchIndex, shelves: Shelves, slack_pause_s: float
    ) -> None:
        """`slack_pause_s` is how long to leave Slack alone after the card has read it, because Slack limits the
        requests per minute."""
        self._desk = desk
        self.index = index
        self._shelves = shelves
        self._slack_pause_s = slack_pause_s
        self.indexing: Slot[Progress] = desk.new_slot()
        self.progress = Progress()
        """Of the update that is on its way, or of the last one."""
        self.search: Search | None = None

    def ask(self, question: str) -> None:
        if not self.index.days or (self.search and self.search.answer.busy):
            return
        search = self.search = Search(question, self._desk.new_slot())

        def on_found(found: FoundPassages) -> None:
            self._desk.show_found([p.email for p in found.passages if p.email])
            search.found = found

        def answer() -> SearchAnswer:
            run, shelves = self._desk.new_run(), self._open(set(SearchSource))
            _, said = asyncio.run(answer_from_search(run, question, self.index, shelves, on_found))
            return said

        self._desk.start(search.answer, answer)

    def update(self, only: Collection[SearchSource] = tuple(SearchSource)) -> None:
        """Does nothing if search is off, or an update is on its way."""
        if not self.index.days:
            return

        def work() -> Progress:
            self.progress = progress = Progress()
            try:
                shelves = self._open(only)
                now = datetime.now().astimezone()
                with run_context(uuid4().hex):
                    asyncio.run(self.index.update(shelves, now, self._wait_for_slack, progress))
            except SearchOffError:  # not a problem: the user has just done that
                logger.info("the search index was not updated any more")
            return progress

        self._desk.start(self.indexing, work)

    def turn_on(self, days: int) -> None:
        self.index.turn_on(days)
        self.indexing = self._desk.new_slot()  # one on its way still has the old number of days
        self.update()

    def turn_off(self) -> None:
        self.search = None
        self.indexing = self._desk.new_slot()
        self.progress = Progress()
        self.index.turn_off()

    def forget(self, card: Card) -> None:
        """The account is disconnected, or the user does not want the card any more."""
        for source, own in CARDS.items():
            if own is card:
                self.search = None
                self.index.forget(source)

    def _open(self, only: Collection[SearchSource]) -> list[Shelf]:
        """The sources that are connected and that the user wants to see."""
        shelves: Sequence[Shelf] = self._shelves()
        return [shelf for shelf in shelves if shelf.source in only and self._is_there(shelf)]

    def _is_there(self, shelf: Shelf) -> bool:
        card = CARDS.get(shelf.source)
        if card is None:
            return True
        account = self._desk.accounts.get(card)
        return card in self._desk.settings.cards and (account is None or account.is_connected())

    async def _wait_for_slack(self, source: SearchSource) -> None:
        if source is not SearchSource.SLACK or not self._slack_pause_s:
            return
        deadline = time.monotonic() + _MAX_WAIT_S
        while self._desk.slack.busy and time.monotonic() < deadline:
            await asyncio.sleep(1)
        await asyncio.sleep(self._slack_pause_s)
