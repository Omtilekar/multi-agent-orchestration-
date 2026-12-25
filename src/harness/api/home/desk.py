"""Gets what the home page shows, in the background, and keeps it in memory only.

Each part has a `Slot` of its own, so one that is slow, broken or not connected does not hold up the others.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock, Thread

from anyio.from_thread import BlockingPortal

from harness.agents.flow import sort_mail
from harness.agents.news import summarize_article
from harness.agents.reply import ReplyWriter
from harness.agents.run import Run
from harness.agents.summary import summarize_email
from harness.connectors.github import GitHub
from harness.connectors.news import NewsClient, open_news
from harness.connectors.slack.api import SlackSignInNeededError
from harness.core.audit import audited_call
from harness.core.github_update import collect_updates
from harness.llm import run_context
from harness.schemas import (
    Article,
    Email,
    EmailResult,
    EmailSummary,
    FoundConversations,
    FoundEmails,
    GitHubUpdate,
    Headline,
    HeadlineList,
    NewsSummary,
    ReplyDraft,
)
from harness.storage import Database

logger = logging.getLogger(__name__)

DAYS = 3
"""Of mail and Slack: today and the two days before."""
STALE_AFTER = timedelta(minutes=30)
MAX_CHANGE_BYTES = 4000
"""Of a draft that the model changes. A longer one would push its instructions out of the context."""


class HomeError(Exception):
    """The message is in our own words and is shown as it is."""


@dataclass
class Slot[T]:
    value: T | None = None
    """The last one that worked. It stays while a new one is on its way, or if that fails."""
    problem: str | None = None
    busy: bool = False

    @property
    def is_new(self) -> bool:
        return self.value is None and self.problem is None and not self.busy


@dataclass
class Reply:
    """What the user and the reply agent have written for one email. Gone when the page is closed."""

    slot: Slot[ReplyDraft] = field(default_factory=Slot)
    wish: str = field(default="", repr=False)
    """What the user typed last, until it has worked."""
    idea: str = field(default="", repr=False)
    text: str = field(default="", repr=False)
    """The draft with what the user changed in it."""
    note: str = ""
    """What came of the last click."""
    writer: ReplyWriter | None = None


@dataclass(frozen=True)
class Sources:
    """Where everything comes from. Made up, for tests and `--fake`, or real."""

    new_run: Callable[[], Run]
    """For one piece of work, with a mailbox, and with Slack if that is connected."""
    github: GitHub
    database: Database
    portal: BlockingPortal
    """The event loop that the news server lives in."""
    explain: Callable[[Exception], str]
    """For the user, without any text from an email, a message or a title."""
    fake_news: Path | None = None
    clean: Callable[[], None] = lambda: None
    """Deletes old records. Runs once a day, because the page can stay open for days."""


class _Snapshot:
    """The emails that are on the page, as a mailbox: the agent sorts exactly those."""

    def __init__(self, found: FoundEmails) -> None:
        self._found = found

    def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
        return self._found


class Desk:
    def __init__(self, sources: Sources) -> None:
        self._sources = sources
        self._news_room = _NewsRoom(sources)
        self._secret = secrets.token_bytes(16)
        self._lock = Lock()
        self._sorted: tuple[object, ...] = ()
        self.updated_at: datetime | None = None
        self.mails: Slot[FoundEmails] = Slot()
        self.sorting: Slot[EmailResult] = Slot()
        self.headlines: Slot[HeadlineList] = Slot()
        self.github: Slot[GitHubUpdate] = Slot()
        self.slack: Slot[FoundConversations] = Slot()
        self._summaries: dict[str, Slot[EmailSummary]] = {}
        self._replies: dict[str, Reply] = {}
        self._drafted: dict[str, Email] = {}
        """Stay here even when they are too old for the list, so that no draft is lost."""
        self._articles: dict[str, Slot[NewsSummary]] = {}

    def refresh(self, *, only_if_old: bool = False) -> None:
        """Get everything again. Parts that are still on their way are left alone."""
        now = datetime.now().astimezone()
        with self._lock:
            before = self.updated_at
            if only_if_old and before and now - before < STALE_AFTER:
                return
            self.updated_at = now
        if before and before.date() != now.date():
            # First, because it rebuilds the database file, and the others write to it.
            self._start(Slot(), self._sources.clean, then=self._get_all)
        else:
            self._get_all()

    def _get_all(self) -> None:
        self._start(self.mails, self._read_mail, then=self._sort_if_new)
        self._start(self.headlines, self._news_room.list_headlines)
        self._start(self.github, self._read_github)
        self._start(self.slack, self._read_slack)

    def key(self, own_id: str) -> str:
        """Stands for an email or a headline in an address, which browsers save. Other after each start."""
        return hmac.new(self._secret, own_id.encode(), hashlib.sha256).hexdigest()[:16]

    def find_mail(self, key: str) -> Email | None:
        with self._lock:
            emails = [
                *(self.mails.value.emails if self.mails.value else []),
                *self._drafted.values(),
            ]
        return next((email for email in emails if self.key(email.id) == key), None)

    def find_headline(self, key: str) -> Headline | None:
        found = self.headlines.value
        return next((h for h in found.headlines if self.key(h.id) == key), None) if found else None

    def was_opened(self, email: Email) -> bool:
        with self._lock:
            return email.id in self._replies

    def summary(self, email: Email, *, again: bool = False) -> Slot[EmailSummary]:
        """The first look at an email starts the model. A failed try is only repeated on request."""
        with self._lock:
            slot = self._summaries.setdefault(email.id, Slot())
        if slot.is_new or (again and slot.value is None):
            self._start(slot, lambda: asyncio.run(summarize_email(self._sources.new_run(), email)))
        return slot

    def article(self, headline: Headline, *, again: bool = False) -> Slot[NewsSummary]:
        with self._lock:
            slot = self._articles.setdefault(headline.id, Slot())
        if slot.is_new or (again and slot.value is None):
            self._start(slot, lambda: self._sum_up(headline))
        return slot

    def reply(self, email: Email) -> Reply:
        with self._lock:
            return self._replies.setdefault(email.id, Reply())

    def write_reply(self, email: Email, wish: str, text: str) -> None:
        """The first wish is the rough idea, which may be empty. Later ones change `text`, the draft as the
        user left it."""
        reply = self.reply(email)
        with self._lock:
            if reply.slot.busy:
                return
            first = reply.slot.value is None
            reply.wish, reply.note = wish, ""
            if not first:
                reply.text = text
                if not wish:
                    reply.note = "Say what should change."
                    return
                if len(text.encode()) > MAX_CHANGE_BYTES:
                    reply.note = "The draft is too long for the model. Change it by hand."
                    return
            self._drafted[email.id] = email

        def write() -> ReplyDraft:
            if reply.writer is None:
                reply.writer = ReplyWriter(self._sources.new_run(), email)
            reply.writer.edited(text)
            draft = asyncio.run(reply.writer.write(wish))
            if first:
                reply.idea = wish
            elif draft.text == text:
                reply.note = "The model changed nothing. Say it in other words, or change the text."
            reply.text, reply.wish = draft.text, ""
            return draft

        self._start(reply.slot, write)

    def _start[T](
        self, slot: Slot[T], work: Callable[[], T], then: Callable[[], None] | None = None
    ) -> None:
        with self._lock:
            if slot.busy:
                return
            slot.busy, slot.problem = True, None

        def run() -> None:
            try:
                slot.value = work()
            except asyncio.CancelledError:  # the page is being closed
                pass
            except Exception as error:  # its message could quote an email
                logger.warning("home page: a part failed: %s", type(error).__name__)
                slot.problem = self._explain(error)
            else:
                if then:
                    then()  # before this one ends, so that the page sees one of the two at work
            finally:
                slot.busy = False

        # A daemon, so that Ctrl+C does not have to wait for the model.
        Thread(target=run, daemon=True).start()

    def _explain(self, error: Exception) -> str:
        return str(error) if isinstance(error, HomeError) else self._sources.explain(error)

    def _read_mail(self) -> FoundEmails:
        run = self._sources.new_run()

        async def search_emails(days: int) -> FoundEmails:
            return await asyncio.to_thread(run.inbox.search, [], _since(run.now, days), False)

        with run_context(run.run_id):
            found = asyncio.run(audited_call(run.audit, "email", search_emails, {"days": DAYS}))
        with self._lock:  # what is no longer on the page is not kept
            kept = {email.id for email in found.emails} | self._drafted.keys()
            self._summaries = {i: slot for i, slot in self._summaries.items() if i in kept}
            self._replies = {i: reply for i, reply in self._replies.items() if i in kept}
        return found

    def _sort_if_new(self) -> None:
        """The model needs a while for it, so not again for the same emails on the same day."""
        found = self.mails.value
        if found is None:
            return
        if self._state(found) == self._sorted and self.sorting.value:
            return

        def sort() -> EmailResult:
            while True:
                emails = self.mails.value or found
                run = self._sources.new_run()
                run.inbox = _Snapshot(emails)
                result = asyncio.run(sort_mail(run, DAYS))
                self._sorted = self._state(emails)
                # A refresh in the meantime may have brought new mail.
                if self.mails.value is None or self._state(self.mails.value) == self._sorted:
                    return result

        self._start(self.sorting, sort)

    @staticmethod
    def _state(found: FoundEmails) -> tuple[object, ...]:
        return (datetime.now().date(), *(email.id for email in found.emails))

    def _read_github(self) -> GitHubUpdate:
        now = datetime.now().astimezone()
        # Not as the daily update: that one covers the time since the last page that it opened.
        return collect_updates(self._sources.github, self._sources.database, now, daily=False)

    def _read_slack(self) -> FoundConversations:
        run = self._sources.new_run()
        workspace = run.workspace
        if workspace is None:
            raise SlackSignInNeededError

        async def read_slack(days: int) -> FoundConversations:
            return await asyncio.to_thread(workspace.read, _since(run.now, days))

        with run_context(run.run_id):
            return asyncio.run(audited_call(run.audit, "slack", read_slack, {"days": DAYS}))

    def _sum_up(self, headline: Headline) -> NewsSummary:
        article = self._news_room.read_article(headline.id)
        if not article.text:
            raise HomeError("The site does not let the harness read this one. Open the article.")
        run = self._sources.new_run()
        return asyncio.run(
            summarize_article(
                article, run_id=run.run_id, settings=run.settings, audit=run.audit, board=run.board
            )
        )


class _NewsRoom:
    """The news server. A new one for each list, because it reads only articles that it listed itself."""

    def __init__(self, sources: Sources) -> None:
        self._sources = sources
        self._lock = Lock()
        self._server: AbstractContextManager[NewsClient] | None = None
        self._client: NewsClient | None = None

    def list_headlines(self) -> HeadlineList:
        run, portal = self._sources.new_run(), self._sources.portal
        server = portal.wrap_async_context_manager(
            open_news(run.audit, run.run_id, self._sources.fake_news)
        )
        client = server.__enter__()
        try:
            found = portal.call(client.list_headlines)
        except BaseException:
            _close(server)
            raise
        with self._lock:
            old, self._server, self._client = self._server, server, client
        if old:
            _close(old)
        return found

    def read_article(self, article_id: str) -> Article:
        with self._lock:
            if self._client is None:
                raise HomeError("The news is not here yet.")
            return self._sources.portal.call(self._client.read_article, article_id)


def _close(server: AbstractContextManager[NewsClient]) -> None:
    try:
        server.__exit__(None, None, None)
    except Exception as error:
        logger.warning("the news server did not stop cleanly: %s", type(error).__name__)


def _since(now: datetime, days: int) -> datetime:
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight - timedelta(days=days - 1)
