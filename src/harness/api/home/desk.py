"""Gets what the home page shows, in the background, and keeps it in memory only.

Each part has a `Slot` of its own, so one that is slow, broken or not connected does not hold up the others.
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import hmac
import logging
import secrets
import time
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial, wraps
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any

from anyio.from_thread import BlockingPortal
from pydantic import BaseModel, ValidationError

from harness.agents import lessons
from harness.agents.alike import find_alike
from harness.agents.flow import sort_mail
from harness.agents.meetings import find_meetings, meeting_key, meeting_title, times_in
from harness.agents.news import summarize_article
from harness.agents.outside import OutsideNews
from harness.agents.remember import suggest_note
from harness.agents.reply import ReplyWriter, has_open_gaps, is_withheld
from harness.agents.run import Run
from harness.agents.summary import CUT_NOTE, NUMBER_NOTE, summarize_email
from harness.agents.unconcerned import find_unconcerned
from harness.api.home.accounts import Account, Extra, Place, SavedButFailedError
from harness.api.home.finder import Finder
from harness.api.home.talker import Talker
from harness.api.home.words import explain_simply
from harness.connectors.calendar import Calendar, CalendarError
from harness.connectors.github import GitHub
from harness.connectors.news import NewsClient, open_news
from harness.connectors.outbox import MaybeSentError, Outbox, OutboxError, answer
from harness.connectors.outside_ai import OutsideAiError
from harness.connectors.slack.api import SlackSignInNeededError
from harness.core.approval import Approvals, Proposal
from harness.core.audit import audited_call
from harness.core.errors import ToolError
from harness.core.github_update import collect_updates
from harness.llm import run_context
from harness.memory import NoteBook, NoteError
from harness.memory.library import Shelves
from harness.memory.notes import for_reply, for_sorting, for_summary
from harness.memory.people import split_sender
from harness.memory.search import SearchIndex
from harness.schemas import (
    Agenda,
    Article,
    Briefing,
    Card,
    Email,
    EmailCategory,
    EmailResult,
    EmailSummary,
    Feedback,
    FoundConversations,
    FoundEmails,
    FoundMeetings,
    GitHubUpdate,
    Headline,
    HeadlineList,
    HomeSettings,
    NewEvent,
    NewReply,
    NewsSummary,
    NoteKind,
    ProposedTime,
    ReplyDraft,
    SenderKind,
    TechnicalSettings,
    Verdict,
)
from harness.schemas.feedback import SUMMARY_VERDICTS
from harness.schemas.search import SearchSource
from harness.storage import Database, FeedbackRepository, SettingsRepository
from harness.voice import VoiceKit

logger = logging.getLogger(__name__)

TICK_S = 20
RETRY_AFTER = timedelta(minutes=5)
"""For a part that failed, because a PC that just woke up may need a moment to get online."""
MAX_RETRIES = 3
SETTINGS = "home"
CALENDAR_DAYS = 30
"""From now on."""
TECHNICAL = "technical"
READ_MAILS = "read_mails"
MAX_READ_MAILS = 2000
"""The ones marked last. Only their IDs are kept."""
_NOT_CONNECTED = {
    "GmailSignInNeededError",
    "SlackSignInNeededError",
    "GitHubSignInNeededError",
    "CalendarSignInNeededError",
    "OutboxSignInNeededError",
}
MAX_CHANGE_BYTES = 4000
IMPORTANT = frozenset({EmailCategory.URGENT, EmailCategory.REPLY})
"""Of a draft that the model changes. A longer one would push its instructions out of the context."""


class HomeError(Exception):
    """The message is in our own words and is shown as it is."""


@dataclass
class Slot[T]:
    value: T | None = None
    """The last one that worked. It stays while a new one is on its way, or if that fails."""
    problem: str | None = None
    busy: bool = False
    updated_at: datetime | None = None
    """When the value came."""
    needs_sign_in: bool = False
    """The problem is that the account is not connected, or no longer."""

    @property
    def is_new(self) -> bool:
        return self.value is None and self.problem is None and not self.busy


class NotConnectedError(HomeError):
    pass


@dataclass
class Connection:
    """The last try to connect an account."""

    slot: Slot[str] = field(default_factory=Slot)
    """The name of the account."""
    link: str = field(default="", repr=False)
    """Where the user signs in. Only while the harness waits for that."""
    note: str = ""
    cancelled: Event = field(default_factory=Event)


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
    sending: Slot[NewReply] = field(default_factory=Slot, repr=False)
    """What was sent, once it is. There is no second one: the user goes on in Gmail."""


@dataclass
class Memo:
    """A note about the sender of one email, until the user saves it."""

    slot: Slot[str] = field(default_factory=Slot, repr=False)
    """What the memory agent suggested. Empty if it found nothing."""
    text: str = field(default="", repr=False)
    """What is in the field, as the user left it."""
    told: str = ""
    """What came of the last click."""


@dataclass
class Adding:
    """What became of one meeting that the user wants in the calendar."""

    slot: Slot[bool] = field(default_factory=Slot)
    typed: Mapping[str, str] = field(default_factory=dict, repr=False)
    """The form as the user sent it, until it has worked."""
    starts_at: datetime | None = None


@dataclass(frozen=True)
class Sources:
    """Where everything comes from. Made up, for tests and `--fake`, or real."""

    new_run: Callable[[], Run]
    """For one piece of work, with a mailbox, and with Slack if that is connected."""
    github: GitHub
    calendar: Calendar
    database: Database
    portal: BlockingPortal
    """The event loop that the news server lives in."""
    explain: Callable[[Exception], str]
    """For the user, without any text from an email, a message or a title."""
    fake_news: Path | None = None
    outbox: Outbox | None = None
    """Only for a reply that the user has approved. None if nothing can be sent."""
    outside: OutsideNews | None = None
    """The AI of another company, for news only. It is off until the user gives it a key."""
    search: SearchIndex | None = None
    """For the Search page. None if there is none."""
    shelves: Shelves = tuple
    """What it searches."""
    slack_pause_s: float = 0
    voice: VoiceKit | None = None
    """For the Talk page. None if this PC has no sound that the harness can use."""
    write_briefing: Callable[[Run], Briefing] | None = None
    clean: Callable[[], None] = lambda: None
    """Deletes old records. Runs once a day, because the page can stay open for days."""
    delete_records: Callable[[], None] = lambda: None
    """Deletes everything that past runs left on this PC, but not the accounts and settings."""
    accounts: Mapping[Place, Account] = field(default_factory=dict)
    open_browser: Callable[[str], object] = lambda url: None
    first_settings: HomeSettings = HomeSettings()  # noqa: RUF009  (it cannot be changed)
    """Until the user saves their own."""


class Sent(BaseModel):
    email_id: str
    """Of the email that was answered."""


class Added(BaseModel):
    new: bool
    """False if it was in the calendar already."""


class _Snapshot:
    """The emails that are on the page, as a mailbox: the agent sorts exactly those."""

    def __init__(self, found: FoundEmails) -> None:
        self._found = found

    def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
        return self._found


class Desk:
    def __init__(self, sources: Sources) -> None:
        self._sources = sources
        self._saved = SettingsRepository(sources.database)
        self.settings = self._load_settings()
        self.technical = self._load_technical()
        self._read = (self._saved.get(READ_MAILS) or "").split()
        self._feedback = FeedbackRepository(sources.database)
        self._corrections = self._feedback.all()
        self.notes = NoteBook(sources.database)
        self._notes_version = 0
        self._alike: dict[str, Verdict] = {}
        self.unconcerned: frozenset[str] = frozenset()
        """The IDs of mails that would be important, but a note says that the user does not care."""
        self.accounts = sources.accounts
        self.connections = {card: Connection() for card in sources.accounts}
        self._retries = 0
        self._tried_at: datetime | None = None
        self._cleaned = datetime.now().date()  # the command has just done it
        self.changed: Callable[[], None] = lambda: None
        """Called when a part has something new, and every few seconds."""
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
        self.agenda: Slot[Agenda] = Slot()
        self.looking: Slot[None] = Slot()
        """For meetings in the mail."""
        self._meetings: dict[str, Slot[FoundMeetings]] = {}
        self._adding: dict[str, Adding] = {}
        self._summaries: dict[str, Slot[EmailSummary]] = {}
        self._replies: dict[str, Reply] = {}
        self._approvals = Approvals[NewReply]()
        self._sending: Slot[None] = Slot()
        """Only says whether the sign-in for sending has ended."""
        self._memos: dict[str, Memo] = {}
        self._drafted: dict[str, Email] = {}
        self._searched: dict[str, Email] = {}
        """Found by the last search, so that they can be opened."""
        self.finder = (
            Finder(self, sources.search, sources.shelves, sources.slack_pause_s)
            if sources.search
            else None
        )
        self.talker = (
            Talker(self, sources.voice, sources.write_briefing, sources.fake_news)
            if sources.voice and sources.write_briefing
            else None
        )
        self._added_count = 0
        """Stay here even when they are too old for the list, so that no draft is lost."""
        self._articles: dict[str, Slot[NewsSummary]] = {}

    @property
    def database(self) -> Database:
        return self._sources.database

    @property
    def outside(self) -> OutsideNews | None:
        return self._sources.outside

    def refresh(self, card: Card | None = None) -> None:
        """Get everything again, or one part. Parts that are still on their way are left alone."""
        if card:
            self._get(card)
            return
        with self._lock:
            self._claim(datetime.now().astimezone())
        self._get_all()

    def _claim(self, now: datetime) -> None:
        self.updated_at = self._tried_at = now
        self._retries = MAX_RETRIES

    def keep_updated(self) -> None:
        """Update as often as the user chose, also while no page is open. Looks at the clock often instead of
        waiting for an hour, because a PC that sleeps would add its sleep to that."""

        def watch() -> None:
            while True:
                time.sleep(TICK_S)
                self.clean_if_due()
                self.update_if_due()
                self._tell()

        Thread(target=watch, daemon=True).start()

    def _tell(self) -> None:
        try:
            self.changed()
        except Exception as error:  # a pop-up must never stop the updates
            logger.warning("what is new could not be told: %s", type(error).__name__)

    def clean_if_due(self) -> None:
        """Before the update, because it rebuilds the database file, and that writes to it."""
        if self._cleaned == datetime.now().date():
            return
        try:
            self._sources.clean()
            self._cleaned = datetime.now().date()
            with self._lock:
                self._corrections = self._feedback.all()
        except Exception as error:  # such as a database that is in use: the next look tries again
            logger.warning("old records were not deleted: %s", type(error).__name__)

    def update_if_due(self) -> None:
        now, every = datetime.now().astimezone(), self.settings.update_every_minutes
        failed: list[Card] = []
        sort_again = False
        with self._lock:
            if not every or self.updated_at is None or self._tried_at is None:
                return
            due = now - self.updated_at >= timedelta(minutes=every)
            if due:
                self._claim(now)
            elif self._retries and now - self._tried_at >= RETRY_AFTER:
                slots = {card: self.slot(card) for card in self.settings.cards}
                failed = [c for c, slot in slots.items() if slot.problem and not slot.needs_sign_in]
                sort_again = self.sorting.problem is not None and Card.MAILS not in failed
                if failed or sort_again:
                    self._retries -= 1
                    self._tried_at = now
        if due:
            self._get_all()
        if sort_again:
            self._sort_if_new()
        for card in failed:
            self._get(card)

    def slot(self, card: Place) -> Slot[Any]:
        slots: dict[Place, Slot[Any]] = {
            Card.MAILS: self.mails,
            Card.NEWS: self.headlines,
            Card.GITHUB: self.github,
            Card.SLACK: self.slack,
            Card.CALENDAR: self.agenda,
            Extra.SENDING: self._sending,
        }
        return slots[card]

    def _get_all(self) -> None:
        for card in self.settings.cards:
            self._get(card)
        self.update_search()

    def _get(self, card: Place) -> None:
        if not isinstance(card, Card) or card not in self.settings.cards:
            return
        if card is Card.MAILS:
            self._start(self.mails, self._if_connected(card, self._read_mail), self._sort_and_look)
        elif card is Card.NEWS:
            self._start(self.headlines, self._news_room.list_headlines)
        elif card is Card.GITHUB:
            self._start(self.github, self._if_connected(card, self._read_github))
        elif card is Card.SLACK:
            self._start(self.slack, self._if_connected(card, self._read_slack))
        else:
            work = self._if_connected(card, self._read_calendar)
            self._start(self.agenda, work, self._look_for_meetings)

    def _if_connected[T](self, card: Card, work: Callable[[], T]) -> Callable[[], T]:
        def checked() -> T:
            account = self.accounts.get(card)
            if account and not account.is_connected():
                raise NotConnectedError(f"{account.name} is not connected.")
            return work()

        return checked

    # ------------------------------------------------------------ settings and accounts

    def _load_settings(self) -> HomeSettings:
        saved = self._saved.get(SETTINGS)
        try:
            if not saved:
                return self._sources.first_settings
            return HomeSettings.model_validate_json(saved).with_new_cards()
        except ValidationError:  # written by another version
            logger.warning("the saved settings of the home page could not be read")
            return self._sources.first_settings

    def _load_technical(self) -> TechnicalSettings:
        saved = self._saved.get(TECHNICAL)
        try:
            return TechnicalSettings.model_validate_json(saved) if saved else TechnicalSettings()
        except ValidationError:  # written by another version
            logger.warning("the saved technical settings could not be read")
            return TechnicalSettings()

    def change_technical(self, new: TechnicalSettings) -> None:
        """The next run uses it."""
        self._saved.set(TECHNICAL, new.model_dump_json())
        self._sorted = ()  # the next refresh sorts again, as more mail may fit now
        self.technical = new

    def change_settings(self, new: HomeSettings) -> None:
        self._saved.set(SETTINGS, new.model_dump_json())
        old, self.settings = self.settings, new
        stale = {card for card in Card if (card in old.cards) != (card in new.cards)}
        if old.days != new.days:
            stale |= {Card.MAILS, Card.SLACK}
        for card in stale:
            if card in new.cards:
                self._empty(card)  # drafts stay
            else:
                self._forget(card)
                self._forget_search(card)
            self._get(card)

    def delete_records(self) -> str:
        """Returns what to say about it."""
        with self._lock:
            slots: list[Slot[Any]] = [self.sorting, *(self.slot(card) for card in Card)]
            slots += [reply.slot for reply in self._replies.values()]
            slots += [reply.sending for reply in self._replies.values()]
            slots += [memo.slot for memo in self._memos.values()]
            slots += self._summaries.values()
            slots += self._articles.values()
            slots += [self.looking, *self._meetings.values()]
            slots += [adding.slot for adding in self._adding.values()]
        if self.finder and self.finder.search:
            slots.append(self.finder.search.answer)
        if self.talker and self.talker.talk:
            slots.append(self.talker.talk.answer)
        if any(slot.busy for slot in slots):  # its records are still being written
            return (
                "Not deleted, because the app is still working on something. Try again in a minute."
            )
        try:
            if self.finder:  # first, because it may be writing
                self.finder.turn_off()
            self._sources.delete_records()
            if self.talker:
                self.talker.forget()
        except Exception as error:
            logger.warning("records were not deleted: %s", type(error).__name__)
            return "Not everything could be deleted. Try again in a minute."
        finally:
            self.forget_feedback()  # again, because the records can fail half way
            self.forget_notes()
        return "The saved records are deleted."

    def connect(self, card: Place, form: Mapping[str, str]) -> None:
        """Waits in the background until the user has signed in, in another tab."""
        account, connection = self.accounts[card], self.connections[card]

        def open_browser(url: str) -> None:
            connection.link = url
            self._sources.open_browser(url)

        def sign_in() -> str:
            connection.note = connection.link = ""
            connection.cancelled.clear()
            try:
                return account.connect(form, open_browser, connection.cancelled)
            except SavedButFailedError as saved:
                show()  # what is there belongs to the account from before
                error = saved.__cause__ or saved
                if getattr(error, "reason", "") != "accessNotConfigured":
                    raise error from None
                raise HomeError(
                    f"You are signed in, but the {account.name} API is not switched on yet. Switch it on"
                    " with the link in the steps, wait a few minutes, and press Refresh."
                ) from None
            finally:
                connection.link = ""

        def show() -> None:
            self._forget(card)
            self._get(card)

        connection.slot.value = None
        self._start(connection.slot, sign_in, then=show)

    def cancel_connect(self, card: Place) -> None:
        self.connections[card].cancelled.set()

    def disconnect(self, card: Place) -> None:
        account, connection = self.accounts[card], self.connections[card]
        if connection.slot.busy:
            return
        connection.slot, connection.note = Slot(), ""
        forgotten = True
        try:
            told = account.disconnect()
        except Exception as error:
            connection.slot.problem = self.explain(error)
        else:
            if card is Card.MAILS:
                with self._lock:
                    self._saved.delete(READ_MAILS)
                    self._read = []
                forgotten = self.forget_feedback()
            searchable = self._forget_search(card)
            connection.note = (
                f"{account.name} is disconnected, and its sign-in is deleted from this PC."
            )
            if not forgotten:
                connection.note += " Your corrections could not be deleted: use Forget all of it."
            if not searchable:
                connection.note += (
                    " What was saved for the search could not be deleted: switch search off."
                )
            if card is Card.MAILS and self.notes.all():
                connection.note += " Your notes in Memory are kept."
            if not told:
                other = f"Also end the access at {account.name} itself."
                connection.note += f" {account.not_told or other}"
        self._forget(card)
        self._get(card)

    def _forget_search(self, card: Place) -> bool:
        """False if it is not gone, such as when another program uses the database."""
        try:
            if self.finder and isinstance(card, Card):
                self.finder.forget(card)
        except Exception as error:
            logger.warning("the search index was not deleted: %s", type(error).__name__)
            return False
        return True

    def _empty(self, card: Place) -> None:
        """What is still on its way ends in the old slot, which nobody looks at any more."""
        with self._lock:
            if card is Card.MAILS:
                self.mails, self.sorting, self._sorted = Slot(), Slot(), ()
            elif card is Card.NEWS:
                self.headlines = Slot()
            elif card is Card.GITHUB:
                self.github = Slot()
            elif card is Card.SLACK:
                self.slack = Slot()
            elif card is Card.CALENDAR:
                self.agenda, self._adding = Slot(), {}
            else:
                self._sending = Slot()

    def _forget(self, card: Place) -> None:
        """Also what was made from it: it belongs to the account from before."""
        self._empty(card)
        if card in (Card.MAILS, Extra.SENDING):
            self._approvals.withdraw_all()
        if self.talker and card in (Card.MAILS, Card.SLACK):
            self.talker.forget()
        if card is Card.MAILS:
            with self._lock:
                self._summaries, self._replies, self._drafted = {}, {}, {}
                self._searched = {}
                self._memos = {}
                self._meetings, self._adding = {}, {}

    def key(self, own_id: str) -> str:
        """Stands for an email or a headline in an address, which browsers save. Other after each start."""
        return hmac.new(self._secret, own_id.encode(), hashlib.sha256).hexdigest()[:16]

    def find_mail(self, key: str) -> Email | None:
        with self._lock:
            emails = [
                *(self.mails.value.emails if self.mails.value else []),
                *self._drafted.values(),
                *self._searched.values(),
            ]
        return next((email for email in emails if self.key(email.id) == key), None)

    def update_search(self, only: Collection[SearchSource] = tuple(SearchSource)) -> None:
        if self.finder:
            self.finder.update(only)

    def show_found(self, emails: Sequence[Email]) -> None:
        """What a search has found can be opened like the mail of the last days, until the next search."""
        with self._lock:
            self._searched = {email.id: email for email in emails}

    def find_headline(self, key: str) -> Headline | None:
        found = self.headlines.value
        return next((h for h in found.headlines if self.key(h.id) == key), None) if found else None

    def is_read(self, email: Email) -> bool:
        return email.id in self._read

    def mark_read(self, email: Email, read: bool) -> None:
        """Only in this app: the harness cannot change anything in Gmail."""
        with self._lock:
            ids = [own_id for own_id in self._read if own_id != email.id]
            ids = [*ids, email.id][-MAX_READ_MAILS:] if read else ids
            self._saved.set(READ_MAILS, " ".join(ids))
            self._read = ids

    # ------------------------------------------------------------ feedback

    @property
    def feedback(self) -> list[Feedback]:
        """What the AI learns from, the oldest first. Nothing if the user does not want that."""
        return self._corrections if self.settings.learn else []

    @property
    def marks(self) -> dict[str, Verdict]:
        """What the user said about the importance of mails, by their IDs."""
        return lessons.marks(self.feedback)

    @property
    def alike(self) -> dict[str, Verdict]:
        """Mails like those that the user has marked, by their IDs. The word of the user about a mail itself goes first."""
        if not self.settings.learn:
            return {}
        said = self.marks
        return {i: verdict for i, verdict in self._alike.items() if i not in said}

    def _compare(self, result: EmailResult, emails: FoundEmails) -> dict[str, Verdict]:
        """Without it, the mail is only sorted as if nothing was marked."""
        try:
            run = self._sources.new_run()
            return asyncio.run(find_alike(run, self.feedback, emails.emails, result.doubtful))
        except Exception as error:
            logger.warning("new mail was not compared: %s", type(error).__name__)
            return {}

    def _leave_out(self, result: EmailResult, emails: FoundEmails) -> frozenset[str]:
        """Without it, a mail that a note rules out can still be shown as important."""
        ids = {item.email_id for item in result.items if item.category in IMPORTANT}
        mails = [email for email in emails.emails if email.id in ids]
        try:
            run = self._sources.new_run()
            found = find_unconcerned(run, self.notes.in_use(), mails, result.doubtful)
            return frozenset(asyncio.run(found))
        except Exception as error:
            logger.warning("mail was not compared with the notes: %s", type(error).__name__)
            return frozenset()

    def _learn(
        self, email: Email, verdict: Verdict, ai_text: str = "", user_text: str = ""
    ) -> bool:
        """False if it was not kept: the user does not want that, or a second click has said the same."""
        if not self.settings.learn:
            return False
        entry = Feedback(
            verdict=verdict,
            email_id=email.id,
            sender=lessons.address(email),
            subject=email.subject,
            ai_text=ai_text,
            user_text=user_text,
            model=self._sources.new_run().settings.model,
            created_at=datetime.now().astimezone(),
        )
        with self._lock:
            mine = [e for e in self._corrections if e.email_id == email.id]
            again = verdict in _AGAIN  # the new summary can be the same as the old one
            if not again and any(_says_the_same(e, entry) for e in mine[-1:]):
                return False
            self._feedback.add(entry)
            self._corrections = [*self._corrections, entry]
            return True

    def forget_feedback(self) -> bool:
        """False if it is not all gone, such as when another program uses the database."""
        try:
            with self._lock:
                self._corrections, self._alike = [], {}
                self._feedback.delete_all()
            self._sources.database.compact()  # else the text stays readable in the file
        except Exception as error:
            logger.warning("corrections were not deleted: %s", type(error).__name__)
            return False
        return True

    def mark_important(self, email: Email, important: bool) -> None:
        """Counts at once for this mail, and for new ones of the same kind when they are sorted. If the critic doubts the
        mail, it is kept without the subject, so that no model reads that again."""
        if self.sorting.value and email.id in self.sorting.value.doubtful:
            email = email.model_copy(update={"subject": ""})
        self._learn(email, Verdict.IMPORTANT if important else Verdict.NOT_IMPORTANT)

    def rate_summary(self, email: Email, verdict: Verdict) -> None:
        """Unless it was good, the summary is written again."""
        with self._lock:
            slot = self._summaries.get(email.id)
        if verdict not in SUMMARY_VERDICTS or slot is None or not self._claim_slot(slot):
            return
        rewrite = False
        text = slot.value.text if slot.value else ""
        try:
            rewrite = (
                bool(text) and self._learn(email, verdict, text) and verdict is not Verdict.GOOD
            )
        finally:
            if not rewrite:
                slot.busy = False
        if rewrite:
            work = partial(self._summarize, email, text if verdict is Verdict.WRONG else "")
            Thread(target=self._fill, args=(slot, work), daemon=True).start()

    def rating(self, email: Email, summary: EmailSummary) -> Verdict | None:
        """What the user said about exactly this summary."""
        said = [
            entry.verdict
            for entry in self.feedback
            if entry.email_id == email.id
            and entry.verdict in SUMMARY_VERDICTS
            and entry.ai_text == summary.text
        ]
        return said[-1] if said else None

    def reply_copied(self, email: Email, text: str) -> None:
        """Compared with the draft of the AI, this shows how the user writes."""
        draft = self.reply(email).slot.value
        if draft:
            text = "\n".join(text.splitlines())  # a form sends other line ends
            verdict = Verdict.KEPT if text.strip() == draft.text.strip() else Verdict.EDITED
            self._learn(email, verdict, draft.text, text)

    def _summarize(self, email: Email, wrong: str = "") -> EmailSummary:
        level = lessons.summary_level(self.feedback)
        notes = for_summary(self.notes.in_use(), email)
        return asyncio.run(summarize_email(self._sources.new_run(), email, level, wrong, notes))

    # ------------------------------------------------------------ notes

    def memo(self, email: Email) -> Memo:
        with self._lock:
            return self._memos.setdefault(email.id, Memo())

    def is_suspicious(self, email: Email) -> bool:
        items = self.sorting.value.items if self.sorting.value else []
        return any(
            item.email_id == email.id and item.category is EmailCategory.SUSPICIOUS
            for item in items
        )

    def takes_notes(self, email: Email) -> bool:
        """Whether the user can note something about the sender. Not for a mail that may be a trap."""
        return (
            self.notes.on
            and bool(split_sender(email.sender)[1])
            and email.kind is not SenderKind.ADVERTISING
            and not is_withheld(email)
            and not self.is_suspicious(email)
        )

    def may_suggest(self, email: Email) -> bool:
        """Only once the critic has read the mail and found nothing in it."""
        with self._lock:
            slot = self._summaries.get(email.id)
        doubtful = self.sorting.value.doubtful if self.sorting.value else []
        return (
            self.takes_notes(email)
            and slot is not None
            and slot.value is not None
            and set(slot.value.warnings) <= {CUT_NOTE, NUMBER_NOTE}
            and email.id not in doubtful
        )

    def suggest_note(self, email: Email) -> None:
        """Into the text field. Nothing is saved."""
        memo = self.memo(email)
        if memo.slot.busy or not self.may_suggest(email):
            return
        memo.told = ""

        def suggest() -> str:
            note = asyncio.run(suggest_note(self._sources.new_run(), email))
            if note:
                memo.text = note
                memo.told = "Not saved yet. Check it, change it, and press Save note."
            else:
                memo.told = "The AI found nothing in this mail that is worth a note."
            return note

        self._start(memo.slot, suggest)

    def save_note(self, email: Email, text: str) -> None:
        """About the sender, by their address, because many people can have one name."""
        memo = self.memo(email)
        if memo.slot.busy or not self.takes_notes(email):
            return
        memo.text = text
        address = split_sender(email.sender)[1].casefold()
        try:
            self.notes.save(
                text,
                NoteKind.PERSON,
                address,
                from_mail=_is_from(text, memo.slot.value or ""),
            )
        except NoteError as error:
            memo.told = f"{error}."
            return
        memo.slot, memo.text, memo.told = Slot(), "", "Saved. The AI remembers it from now on."
        self.notes_changed()

    def notes_changed(self) -> None:
        self._notes_version += 1  # the next refresh sorts again, with the notes as they are now
        self.update_search([SearchSource.NOTE])

    def forget_notes(self) -> bool:
        with self._lock:
            self._memos = {i: memo for i, memo in self._memos.items() if memo.slot.busy}
        self.unconcerned = frozenset()
        self.notes_changed()
        return self.notes.forget_all()

    def was_opened(self, email: Email) -> bool:
        with self._lock:
            return email.id in self._replies

    def summary(self, email: Email, *, again: bool = False) -> Slot[EmailSummary]:
        """The first look at an email starts the model. A failed try is only repeated on request."""
        with self._lock:
            slot = self._summaries.setdefault(email.id, Slot())
        if slot.is_new or (again and slot.value is None):
            self._start(slot, partial(self._summarize, email))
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

    def typed(self, email: Email, wish: str, text: str, note: str | None = None) -> None:
        """Keeps what is in the reply form when the user clicks on something else. Without a draft, there is no `text`,
        and without the field for a note, no `note`."""
        if note is not None and not (memo := self.memo(email)).slot.busy:
            memo.text = note
        with self._lock:
            reply = self._replies.get(email.id)
            if reply is None or reply.slot.busy or self.is_settled(email):
                return
            reply.wish = wish or reply.wish
            if reply.slot.value and text.strip():
                reply.text = text

    def write_reply(self, email: Email, wish: str, text: str) -> None:
        """The first wish is the rough idea, which may be empty. Later ones change `text`, the draft as the
        user left it."""
        reply = self.reply(email)
        with self._lock:
            if reply.slot.busy or self.is_settled(email):
                return
            first = reply.slot.value is None
            reply.wish, reply.note = wish, ""
            if not first:
                reply.text = text
                if not wish:
                    reply.note = "Say what should change."
                    return
                if len(text.encode()) > MAX_CHANGE_BYTES:
                    reply.note = "The draft is too long for the AI. Change it by hand."
                    return
            self._drafted[email.id] = email

        def write() -> ReplyDraft:
            if reply.writer is None:
                habits = lessons.reply_habits(self.feedback)
                run = self._sources.new_run()
                reply.writer = ReplyWriter(run, email, self.settings.tone, habits)
            reply.writer.use_notes(for_reply(self.notes.in_use(), email))
            reply.writer.edited(text)
            draft = asyncio.run(reply.writer.write(wish))
            if first:
                reply.idea = wish
            elif draft.text == text:
                reply.note = "The AI changed nothing. Say it in other words, or change the text."
            reply.text, reply.wish = draft.text, ""
            return draft

        self._start(reply.slot, write)

    # ------------------------------------------------------------ sending a reply

    def can_send_to(self, email: Email) -> bool:
        """Whether an answer to this mail could be sent from here, once sending is connected."""
        return (
            self._sources.outbox is not None
            and bool(email.answer_to)
            and email.kind in (SenderKind.PERSON, SenderKind.AUTOMATED)
            and not is_withheld(email)
            and not self.is_suspicious(email)
        )

    def sending_is_connected(self) -> bool:
        account = self.accounts.get(Extra.SENDING)
        try:
            return account is None or account.is_connected()
        except Exception as error:  # Credential Manager: the Profile page explains it
            logger.warning("the sign-in could not be read: %s", type(error).__name__)
            return False

    def waiting_reply(self, email: Email) -> Proposal[NewReply] | None:
        """What the page asks the user to approve."""
        return self._approvals.waiting(email.id)

    def is_settled(self, email: Email) -> bool:
        """Whether the draft can no longer change: the user is asked about it, or it is on its way or sent."""
        with_reply = self._replies.get(email.id)
        sending = with_reply.sending if with_reply else None
        return self.waiting_reply(email) is not None or bool(
            sending and (sending.busy or sending.value)
        )

    def propose_reply(self, email: Email, text: str) -> None:
        """Sends nothing: the page shows what would go to whom, and asks."""
        reply = self.reply(email)
        if reply.slot.busy or self.is_settled(email) or not self.can_send_to(email):
            return
        reply.text, reply.note = text, ""
        if has_open_gaps(reply.slot.value, text):
            reply.note = "Fill in the [gaps] first."
            return
        action = answer(email, text)
        if action is None:
            reply.note = "There is nothing to send yet."
            return
        reply.sending.problem = None
        self._approvals.propose(email.id, action)

    def withdraw_reply(self, email: Email) -> None:
        self._approvals.withdraw(email.id)

    def send_reply(self, email: Email, proposal_id: str) -> None:
        """Only for the click of the user on Send, below exactly this reply. Each yes counts once."""
        outbox, reply = self._sources.outbox, self.reply(email)
        if outbox is None or not self.can_send_to(
            email
        ):  # such as when the critic has just read it
            self.withdraw_reply(email)
            reply.note = "Not sent, because this app does not answer this mail."
            return
        if not self._claim_slot(reply.sending):
            return
        action = None if reply.sending.value else self._approvals.approve(email.id, proposal_id)
        if action is None:
            reply.sending.busy = False
            if not reply.sending.value:
                reply.note = "Not sent, because this was not the latest version. Check it again."
            return

        async def send_reply(email_id: str) -> Sent:
            await asyncio.to_thread(outbox.send, action)
            return Sent(email_id=email_id)

        def work() -> NewReply:
            try:
                self._recorded("outbox", send_reply, {"email_id": email.id}, OutboxError)
            except OutboxError as error:
                self._sending.needs_sign_in = type(error).__name__ in _NOT_CONNECTED
                raise
            except (
                Exception
            ) as error:  # something that nobody has thought of, perhaps after it was sent
                logger.error("sending ended with %s", type(error).__name__)
                raise MaybeSentError from None
            return action

        def learn() -> None:
            self.reply_copied(email, action.text)

        Thread(target=self._fill, args=(reply.sending, work, learn), daemon=True).start()

    def new_run(self) -> Run:
        return self._sources.new_run()

    @staticmethod
    def new_slot[T]() -> Slot[T]:
        return Slot()

    def start[T](self, slot: Slot[T], work: Callable[[], T]) -> None:
        """In the background, unless the slot is busy."""
        self._start(slot, work)

    def _start[T](
        self, slot: Slot[T], work: Callable[[], T], then: Callable[[], None] | None = None
    ) -> None:
        if not self._claim_slot(slot):
            return

        # A daemon, so that Ctrl+C does not have to wait for the model.
        Thread(target=self._fill, args=(slot, work, then), daemon=True).start()

    def _claim_slot(self, slot: Slot[Any]) -> bool:
        with self._lock:
            if slot.busy:
                return False
            slot.busy, slot.problem, slot.needs_sign_in = True, None, False
            return True

    def _fill[T](
        self, slot: Slot[T], work: Callable[[], T], then: Callable[[], None] | None = None
    ) -> None:
        """The slot must be claimed."""
        try:
            slot.value = work()
            slot.updated_at = datetime.now().astimezone()
        except asyncio.CancelledError:  # the page is being closed
            pass
        except Exception as error:  # its message could quote an email
            logger.warning("home page: a part failed: %s", type(error).__name__)
            name = getattr(error, "error_type", type(error).__name__)
            slot.needs_sign_in = isinstance(error, NotConnectedError) or name in _NOT_CONNECTED
            slot.problem = self.explain(error)
        else:
            if then:
                then()  # before this one ends, so that the page sees one of the two at work
        finally:
            slot.busy = False
        self._tell()

    def explain(self, error: Exception) -> str:
        if isinstance(error, HomeError):
            return str(error)
        text = self._sources.explain(error)
        return text if self.technical.on else explain_simply(error, text)

    def _read_mail(self) -> FoundEmails:
        slot = self.mails
        run = self._sources.new_run()

        async def search_emails(days: int) -> FoundEmails:
            return await asyncio.to_thread(run.inbox.search, [], _since(run.now, days), False)

        with run_context(run.run_id):
            found = asyncio.run(
                audited_call(run.audit, "email", search_emails, {"days": self.settings.days})
            )
        with self._lock:  # what is no longer on the page is not kept
            if self.mails is not slot:  # the account or the settings have changed meanwhile
                return found
            kept = {email.id for email in found.emails} | self._drafted.keys()
            kept |= self._searched.keys()
            self._summaries = {i: slot for i, slot in self._summaries.items() if i in kept}
            self._replies = {i: reply for i, reply in self._replies.items() if i in kept}
            self._memos = {i: memo for i, memo in self._memos.items() if i in kept}
            self._meetings = {i: slot for i, slot in self._meetings.items() if i in kept}
            keys = {
                meeting_key(email, time)
                for email in (*found.emails, *self._drafted.values(), *self._searched.values())
                if (seen := self._meetings.get(email.id)) and seen.value
                for time in seen.value.times
            }
            self._adding = {k: a for k, a in self._adding.items() if k in keys or a.slot.busy}
        return found

    @property
    def is_sorted(self) -> bool:
        """Whether the email agent and the critic have seen exactly the mail that is on the page."""
        found, slot = self.mails.value, self.sorting
        done = slot.value is not None and not slot.busy and slot.problem is None
        return done and found is not None and self._state(found) == self._sorted

    def _sort_if_new(self) -> None:
        """The model needs a while for it, so not again for the same emails on the same day."""
        found = self.mails.value
        if found is None:
            return
        if self._state(found) == self._sorted and self.sorting.value:
            return

        slot, days = self.sorting, self.settings.days

        def sort() -> EmailResult:
            while True:
                emails = self.mails.value or found
                run = self._sources.new_run()
                run.inbox = _Snapshot(emails)
                state = self._state(emails)
                notes = for_sorting(self.notes.in_use(), emails.emails)
                result = asyncio.run(sort_mail(run, days, notes))
                alike = self._compare(result, emails)
                unconcerned = self._leave_out(result, emails)
                if self.sorting is not slot:
                    return result
                self._alike, self.unconcerned = alike, unconcerned
                self._sorted = state
                # A refresh in the meantime may have brought new mail, or the user may have changed a note.
                if self.mails.value is None or self._state(self.mails.value) == self._sorted:
                    return result

        self._start(slot, sort)

    def _state(self, found: FoundEmails) -> tuple[object, ...]:
        return (datetime.now().date(), self._notes_version, *(email.id for email in found.emails))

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
            return asyncio.run(
                audited_call(run.audit, "slack", read_slack, {"days": self.settings.days})
            )

    # ------------------------------------------------------------ calendar and meetings

    def _read_calendar(self) -> Agenda:
        async def read_calendar(days: int) -> Agenda:
            now = datetime.now().astimezone()
            until = now + timedelta(days=days)
            return await asyncio.to_thread(self._sources.calendar.read, now, until)

        while True:
            added = self._added_count
            agenda = self._ask_calendar(read_calendar, {"days": CALENDAR_DAYS})
            if added == self._added_count:  # else it may lack what was added meanwhile
                self._drop_deleted(agenda)
                return agenda

    def _drop_deleted(self, agenda: Agenda) -> None:
        """A meeting that the user has deleted in the calendar can be added again."""
        if agenda.more:
            return
        with self._lock:
            self._adding = {
                key: adding
                for key, adding in self._adding.items()
                if not adding.slot.value
                or adding.starts_at is None
                or adding.starts_at >= agenda.until
                or any(event.id.startswith(key) for event in agenda.events)
            }

    def _ask_calendar[T: BaseModel](
        self, work: Callable[..., Awaitable[T]], args: Mapping[str, Any]
    ) -> T:
        return self._recorded("calendar", work, args, CalendarError)

    def _recorded[T: BaseModel](
        self,
        name: str,
        work: Callable[..., Awaitable[T]],
        args: Mapping[str, Any],
        expected: type[Exception],
    ) -> T:
        """In the audit log, so `args` must hold nothing of an event or a mail. An `expected` error comes back as it is."""
        problem: Exception | None = None

        @wraps(work)
        async def watched(**given: Any) -> T:
            nonlocal problem
            try:
                return await work(**given)
            except expected as error:  # else only its class name would be left
                problem = error
                raise

        run = self._sources.new_run()
        try:
            with run_context(run.run_id):
                return asyncio.run(audited_call(run.audit, name, watched, args))
        except ToolError:
            if problem is None:
                raise
        raise problem

    @property
    def offers_meetings(self) -> bool:
        """Only if they could be added. Until then, no model has to look for them."""
        return Card.CALENDAR in self.settings.cards and self.agenda.value is not None

    def meetings(self, email: Email) -> Slot[FoundMeetings] | None:
        """The first look at an email starts the model, if the email has a time in it."""
        if not self.offers_meetings:
            return None
        slot = self._meetings_slot(email)
        if slot.is_new:
            self._start(slot, partial(self._find_meetings, email))
        return slot

    def _meetings_slot(self, email: Email) -> Slot[FoundMeetings]:
        with self._lock:
            slot = self._meetings.setdefault(email.id, Slot())
        if slot.is_new and (is_withheld(email) or not times_in(email, datetime.now().astimezone())):
            slot.value = FoundMeetings(times=[])
        return slot

    def _find_meetings(self, email: Email) -> FoundMeetings:
        return asyncio.run(find_meetings(self._sources.new_run(), email))

    def _sort_and_look(self) -> None:
        self._sort_if_new()
        self._look_for_meetings()

    def _look_for_meetings(self) -> None:
        """In all mail on the page, one after the other, so that the calendar can show them."""
        if self.offers_meetings:
            self._start(self.looking, self._look)

    def _look(self) -> None:
        seen = set[str]()
        # Looks at the list again each time: a refresh may have brought new mail.
        while found := self.mails.value:
            email = next((email for email in found.emails if email.id not in seen), None)
            if email is None:
                return
            seen.add(email.id)
            slot = self._meetings_slot(email)
            failed = slot.problem or (slot.value and not slot.value.checked)
            if (slot.is_new or failed) and self._claim_slot(slot):
                self._fill(slot, partial(self._find_meetings, email))

    def found_meetings(self) -> list[tuple[Email, ProposedTime]]:
        """The first time of each email that still needs a click. Only what the model called a meeting, and not from an
        email that the critic doubts: the note about that is in the open mail."""
        now, found = datetime.now().astimezone(), []
        doubtful = self.sorting.value.doubtful if self.sorting.value else []
        for email in self.mails.value.emails if self.mails.value and self.offers_meetings else []:
            with self._lock:
                slot = self._meetings.get(email.id)
            if email.id in doubtful or slot is None or not (slot.value and slot.value.checked):
                continue
            times = slot.value.times
            if any(self._is_planned(email, time) for time in times):
                continue
            if coming := [time for time in times if time.starts_at > now]:
                found.append((email, coming[0]))
        return sorted(found, key=lambda entry: entry[1].starts_at)

    def _is_planned(self, email: Email, time: ProposedTime) -> bool:
        """Also if it was added from an earlier mail with the same subject and sender."""
        events = self.agenda.value.events if self.agenda.value else []
        title = meeting_title(email)
        return self.is_added(meeting_key(email, time)) or any(
            event.title == title and event.starts_at == time.starts_at for event in events
        )

    def is_added(self, key: str) -> bool:
        events = self.agenda.value.events if self.agenda.value else []
        return bool(self.adding(key).slot.value) or any(e.id.startswith(key) for e in events)

    def adding(self, key: str) -> Adding:
        with self._lock:
            return self._adding.setdefault(key, Adding())

    def add_meeting(self, key: str, event: NewEvent | None, typed: Mapping[str, str]) -> None:
        """Only for a click of the user. `event` is None if what they typed is no time to come."""
        adding = self.adding(key)
        if adding.slot.busy or self.is_added(key):
            return
        adding.typed = typed
        if event is None:
            adding.slot.problem = (
                "Not added. Check the title, day and times: the meeting must be still to come, and end"
                " after it starts."
            )
            return

        async def add_event(event_id: str) -> Added:
            return Added(new=await asyncio.to_thread(self._sources.calendar.add, event))

        agenda = self.agenda

        def read_again() -> None:  # here, so that the page shows it as it is in the calendar
            if self.agenda is agenda and self._claim_slot(agenda):  # else the account has changed
                self._fill(agenda, self._if_connected(Card.CALENDAR, self._read_calendar))

        def add() -> bool:
            self._ask_calendar(add_event, {"event_id": key})
            adding.typed, adding.starts_at = {}, event.starts_at
            with self._lock:
                self._added_count += 1
            return True

        self._start(adding.slot, add, then=read_again)

    def _sum_up(self, headline: Headline) -> NewsSummary:
        article = self._news_room.read_article(headline.id)
        if not article.text:
            raise HomeError("The site does not let this app read this one. Open the article.")
        problem = None
        try:
            if (gate := self._sources.outside) and (summary := gate.summarize(article)):
                return summary
        except OutsideAiError as error:
            problem = str(error)
        run = self._sources.new_run()
        summary = asyncio.run(
            summarize_article(
                article, run_id=run.run_id, settings=run.settings, audit=run.audit, board=run.board
            )
        )
        return summary.model_copy(update={"outside_problem": problem})


def _is_from(note: str, suggested: str) -> bool:
    """Whether the user saved the suggestion, perhaps with changes, and not something of their own."""
    return bool(suggested) and difflib.SequenceMatcher(None, note, suggested).ratio() > 0.5


_AGAIN = SUMMARY_VERDICTS - {Verdict.GOOD}


def _says_the_same(one: Feedback, other: Feedback) -> bool:
    ignored = {"created_at", "model"}
    return one.model_dump(exclude=ignored) == other.model_dump(exclude=ignored)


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
