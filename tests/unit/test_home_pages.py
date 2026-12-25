"""How the home page words dates."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from harness.api.home.pages import clock, moment, tag
from harness.schemas import Email, EmailCategory, EmailItem

NOW = datetime(2027, 1, 12, 8, 20, tzinfo=UTC)  # a Tuesday


@pytest.mark.parametrize(
    ("deadline", "days_ago", "expected"),
    [
        ("today", 0, "Due today"),
        ("by tomorrow", 1, "Due today"),
        ("before tonight", 1, "Was due yesterday"),
        ("by Sunday", 3, "Was due Sunday"),
        ("by Friday noon", 0, "Due Friday"),
        ("before January 20", 0, "Before January 20"),
        ("as soon as you possibly can", 0, "Needs a reply"),
        (None, 0, "Needs a reply"),
    ],
)
def test_the_label_names_the_day_as_seen_from_today(
    deadline: str | None, days_ago: int, expected: str
) -> None:
    received = NOW - timedelta(days=days_ago)
    email = Email(id="1", sender="a", subject="b", received_at=received, unread=True, body="c")
    item = EmailItem(email_id="1", category=EmailCategory.REPLY, summary="d", deadline=deadline)
    assert tag(item, email, NOW) == expected


def test_times() -> None:
    midnight = NOW.replace(hour=0, minute=5)
    assert moment(midnight, NOW).endswith("M")
    assert moment(midnight - timedelta(hours=1), NOW) == "Yesterday"
    assert moment(NOW - timedelta(days=3), NOW) == "Saturday"
    assert moment(NOW - timedelta(days=9), NOW) == "Jan 3"
    local = datetime(2027, 1, 12, 12, 5).astimezone()
    assert clock(local) == "12:05 PM"
    assert clock(local.replace(hour=0)) == "12:05 AM"
