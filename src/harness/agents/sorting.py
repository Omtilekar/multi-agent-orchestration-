"""Rules that code can check about how the email agent sorts mail and how sure it says it is."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from harness.schemas import Confidence, Email, EmailCategory, ReportItem, SenderKind

_NEEDS_ACTION = {EmailCategory.URGENT, EmailCategory.REPLY}
MAX_DEADLINE_CHARS = 100
_IN_DAYS = {"today": 0, "tonight": 0, "tomorrow": 1}
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_BY_CONFIDENCE = [Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH]


def misfit(item: ReportItem, email: Email) -> str | None:
    """Why this email cannot have that category, or None if it can. Quotes nothing from the email."""
    if item.category not in _NEEDS_ACTION:
        return None
    if email.kind is SenderKind.ADVERTISING:
        return f"is advertising, so it cannot be {item.category}"
    if email.kind is SenderKind.BULK and not quoted_deadline(item, email):
        return f"was sent to many people and has no deadline, so it cannot be {item.category}"
    return None


def corrected(item: ReportItem, email: Email, now: datetime) -> EmailCategory:
    if not misfit(item, email):
        due = due_day(quoted_deadline(item, email) or "", email.received_at.astimezone(now.tzinfo))
        soon = due in (now.date(), now.date() + timedelta(days=1))
        return EmailCategory.URGENT if soon and item.category in _NEEDS_ACTION else item.category
    return EmailCategory.JUNK if email.kind is SenderKind.ADVERTISING else EmailCategory.FYI


def quoted_deadline(item: ReportItem, email: Email) -> str | None:
    """The deadline, if those words really are in the email."""
    words = _plain(item.deadline or "")
    if len(item.deadline or "") > MAX_DEADLINE_CHARS:  # a copied paragraph, not a deadline
        return None
    return item.deadline if words and words in _plain(f"{email.subject} {email.body}") else None


def due_day(deadline: str, received: datetime) -> date | None:
    """The day that a quoted deadline means, seen from the day the email came. None if the words name no
    day, or could mean two. The model gets such dates wrong."""
    words = _plain(deadline).split()
    if "next" in words:
        return None
    day = received.date()
    named = {day + timedelta(days=_IN_DAYS[word]) for word in words if word in _IN_DAYS}
    named |= {
        day + timedelta(days=(_WEEKDAYS.index(word) - day.weekday()) % 7)
        for word in words
        if word in _WEEKDAYS
    }
    return named.pop() if len(named) == 1 else None


def _plain(text: str) -> str:
    """Only words, so other quotes, spaces or a final full stop make no difference."""
    kept = "".join(char if char.isalnum() else " " for char in text.casefold())
    return f" {' '.join(kept.split())} " if kept.strip() else ""


def cap_confidence(stated: Confidence, *, shown: int, left_out: int, doubts: bool) -> Confidence:
    """A small model says "high" even if it saw only part of the mail."""
    limit = Confidence.HIGH
    if left_out or doubts:
        limit = Confidence.LOW if left_out > shown else Confidence.MEDIUM
    return min(stated, limit, key=_BY_CONFIDENCE.index)
