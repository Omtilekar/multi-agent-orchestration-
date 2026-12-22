"""The email agent's only tool, and what it has shown the model so far."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from datetime import datetime, timedelta

from harness.connectors.gmail.inbox import Inbox
from harness.schemas import Email, EmailSearchResult, EmailView

MAX_BODY_CHARS = 1000
MAX_HEADER_CHARS = 200
MAX_DAYS = 90

_TAG = "untrusted_email"
_TAG_IN_TEXT = re.compile(_TAG, re.IGNORECASE)


class EmailTools:
    """Make a new one for each run: it numbers the emails and keeps to a text budget.

    `max_bytes` covers all searches of one prompt together, because every result stays in it. It
    counts UTF-8 bytes, because a character outside plain English costs more of the context.
    """

    def __init__(self, inbox: Inbox, now: datetime, max_bytes: int) -> None:
        self._inbox = inbox
        self._now = now
        self._max_bytes = max_bytes
        self._bytes_left = max_bytes
        self._left_out: set[str] = set()
        self._numbers: dict[str, int] = {}
        self.shown: dict[int, Email] = {}
        """Every email the model has seen, by the number it was given."""
        self.searches = 0

    def start_prompt(self) -> None:
        """The model starts again with an empty context, so the whole budget is free."""
        self._bytes_left = self._max_bytes

    @property
    def left_out(self) -> int:
        """Emails that matched a search but were never shown."""
        return len(self._left_out - self._numbers.keys())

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
        midnight = self._now.replace(hour=0, minute=0, second=0, microsecond=0)
        since = midnight - timedelta(days=min(max(days, 1), MAX_DAYS) - 1)
        # In a thread, so the wait for Gmail does not hold up other agents.
        found = await asyncio.to_thread(self._inbox.search, words.split(), since, unread_only)
        self.searches += 1

        views: list[EmailView] = []
        missed = list(found.not_loaded)
        for email in found.emails:
            number = self._numbers.get(email.id, len(self._numbers) + 1)
            view = self._view(number, email)
            size = len(view.model_dump_json().encode())
            if size > self._bytes_left:
                missed.append(email.id)
                continue
            self._bytes_left -= size
            self._numbers[email.id] = number
            self.shown[number] = email
            views.append(view)
        self._left_out.update(missed)
        return EmailSearchResult(emails=views, left_out=len(missed))

    def _view(self, number: int, email: Email) -> EmailView:
        body = _visible(email.body)
        text = (
            f"From: {_visible(email.sender)[:MAX_HEADER_CHARS]}\n"
            f"Subject: {_visible(email.subject)[:MAX_HEADER_CHARS]}\n\n{body[:MAX_BODY_CHARS]}"
        )
        text = _TAG_IN_TEXT.sub("[removed]", text)  # so an email cannot end its own block
        return EmailView(
            number=number,
            received=describe_time(email.received_at, self._now),
            unread=email.unread,
            cut=len(body) > MAX_BODY_CHARS,
            text=f"<{_TAG}>\n{text}\n</{_TAG}>",
        )


def _visible(text: str) -> str:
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
