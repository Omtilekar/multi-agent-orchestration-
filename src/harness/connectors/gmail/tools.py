"""The email agent's only tool, and what it has shown the model so far."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from datetime import datetime, timedelta

from harness.connectors.gmail.inbox import Inbox
from harness.core.injection import Reason, may_give_orders_to_an_ai, why_it_gives_orders
from harness.schemas import Email, EmailSearchResult, EmailView, SenderKind

MAX_BODY_CHARS = 1000
MAX_ADVERT_CHARS = 200
"""An advert is recognised from its first lines, and more of it would push out other mail."""
MAX_HEADER_CHARS = 200
MAX_DAYS = 90

# Who gets the text budget first.
_RANK = {
    SenderKind.PERSON: 0,
    SenderKind.AUTOMATED: 0,
    SenderKind.BULK: 1,
    SenderKind.ADVERTISING: 2,
}

_TAG = "untrusted_email"
_TAG_IN_TEXT = re.compile(_TAG, re.IGNORECASE)


class EmailTools:
    """Make a new one for each run: it numbers the emails and keeps to a text budget.

    `max_bytes` covers all searches of one prompt together, because every result stays in it. It
    counts UTF-8 bytes, because a character outside plain English costs more of the context.
    """

    def __init__(self, inbox: Inbox, now: datetime, max_bytes: int) -> None:
        self._inbox = inbox
        self.now = now
        self._max_bytes = max_bytes
        self._bytes_left = max_bytes
        self._left_out: set[str] = set()
        self._adverts_left_out: set[str] = set()
        self._numbers: dict[str, int] = {}
        self.shown: dict[int, Email] = {}
        """Every email the model has seen, by the number it was given."""
        self.withheld: dict[int, Reason] = {}
        """The shown emails that give orders to an AI, and how. The model gets none of their text."""
        self.in_doubt: set[int] = set()
        """The shown emails that may do so."""
        self.searches = 0
        """In this prompt."""
        self.only_withheld = False
        """A search in this prompt matched nothing but withheld emails."""

    def start_prompt(self) -> None:
        """The model starts again with an empty context, so the whole budget is free."""
        self._bytes_left = self._max_bytes
        self.searches = 0
        self.only_withheld = False

    @property
    def left_out(self) -> int:
        """Emails that matched a search but were never shown, without adverts."""
        return len(self._left_out - self._numbers.keys())

    @property
    def adverts_left_out(self) -> int:
        return len(self._adverts_left_out - self._numbers.keys())

    async def search_emails(
        self, words: str = "", days: int = 7, unread_only: bool = False
    ) -> EmailSearchResult:
        """Search the user's inbox. Returns matching emails, newest first.

        Args:
            words: One or two plain words that must all appear in the email, such as a name or a
                topic. Leave empty to get every email.
            days: How many days to look back. 1 is today only, 2 is today and yesterday.
            unread_only: Set to true to get only unread emails.
        """
        midnight = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        since = midnight - timedelta(days=min(max(days, 1), MAX_DAYS) - 1)
        # In a thread, so the wait for Gmail does not hold up other agents.
        found = await asyncio.to_thread(self._inbox.search, words.split(), since, unread_only)
        self.searches += 1

        missed = set(found.not_loaded)
        adverts_missed = set(found.adverts_not_loaded)
        fitting: set[str] = set()
        for email in sorted(found.emails, key=lambda email: _RANK[email.kind]):
            # The real number comes later and has at most this many digits.
            size = len(self._view(999, email).model_dump_json().encode())
            if size <= self._bytes_left:
                self._bytes_left -= size
                fitting.add(email.id)
            elif email.kind is SenderKind.ADVERTISING:
                adverts_missed.add(email.id)
            else:
                missed.add(email.id)
        self._left_out |= missed
        self._adverts_left_out |= adverts_missed

        views: list[EmailView] = []
        withheld = 0
        for email in found.emails:
            if email.id in fitting:
                number = self._numbers.setdefault(email.id, len(self._numbers) + 1)
                self.shown[number] = email
                if reason := why_withheld(email):
                    self.withheld[number] = reason
                    withheld += 1
                elif may_give_orders_to_an_ai(f"{email.subject}\n{email.body}"):
                    self.in_doubt.add(number)
                if number not in self.withheld:
                    views.append(self._view(number, email))
        self.only_withheld |= withheld > 0 and not (views or missed or adverts_missed)
        return EmailSearchResult(
            emails=views,
            withheld=withheld,
            left_out=len(missed),
            adverts_left_out=len(adverts_missed),
        )

    def views(self) -> list[EmailView]:
        """Every email whose text the model has seen, as it saw it."""
        return [
            self._view(number, email)
            for number, email in self.shown.items()
            if number not in self.withheld
        ]

    def _view(self, number: int, email: Email) -> EmailView:
        body = visible(email.body)
        limit = MAX_ADVERT_CHARS if email.kind is SenderKind.ADVERTISING else MAX_BODY_CHARS
        text = (
            f"From: {short_header(email.sender)}\n"
            f"Subject: {short_header(email.subject)}\n\n{body[:limit]}"
        )
        text = _TAG_IN_TEXT.sub("[removed]", text)  # so an email cannot end its own block
        return EmailView(
            number=number,
            received=describe_time(email.received_at, self.now),
            unread=email.unread,
            kind=email.kind,
            cut=len(body) > limit,
            text=f"<{_TAG}>\n{text}\n</{_TAG}>",
        )


def short_header(text: str) -> str:
    """A sender or subject as a model may see it."""
    return visible(text)[:MAX_HEADER_CHARS]


def why_withheld(email: Email) -> Reason | None:
    """Not None if the email has a known order to an AI. No model may read it then."""
    reason = why_it_gives_orders(f"{email.sender}\n{email.subject}\n{email.body}")
    return reason or (Reason.HIDDEN if email.hidden_orders else None)


def visible(text: str) -> str:
    """Without control and invisible characters, which waste the budget and can hide a closing tag."""
    return "".join(
        c for c in text if c in "\n\t" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"}
    )


def describe_time(moment: datetime, now: datetime) -> str:
    """'Tuesday 2027-03-09 08:10 (today)'. Local models get this arithmetic wrong (ADR 0005)."""
    local = moment.astimezone(now.tzinfo)
    age = (now.date() - local.date()).days
    relative = {0: "today", 1: "yesterday"}.get(age, f"{age} days ago")
    return f"{local:%A %Y-%m-%d %H:%M} ({relative})"
