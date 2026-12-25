"""The rules that overrule the model's sorting of mail. All mail here is made up."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from harness.agents.sorting import cap_confidence, corrected, misfit, quoted_deadline
from harness.schemas import Confidence, Email, EmailCategory, ReportItem, SenderKind


def email(kind: SenderKind, body: str = "Please pay the bill by Friday, 5  pm.") -> Email:
    now = datetime(2027, 3, 9, tzinfo=UTC)
    return Email(
        id="a", sender="s", subject="Bill", received_at=now, unread=True, kind=kind, body=body
    )


def item(category: str, deadline: str | None = None) -> ReportItem:
    return ReportItem(
        email=1, category=EmailCategory(category), deadline=deadline, summary="summary"
    )


@pytest.mark.parametrize(
    ("kind", "category", "deadline", "expected"),
    [
        ("advertising", "urgent", "by Friday", "junk"),
        ("advertising", "reply", None, "junk"),
        ("advertising", "suspicious", None, "suspicious"),
        ("bulk", "urgent", None, "fyi"),
        ("bulk", "reply", "by Monday", "fyi"),  # not in the email
        ("bulk", "urgent", "by Friday", "urgent"),
        ("bulk", "junk", None, "junk"),
        ("automated", "urgent", None, "urgent"),  # such as a failed payment
        ("person", "reply", None, "reply"),
    ],
)
def test_category(kind: str, category: str, deadline: str | None, expected: str) -> None:
    mail, given = email(SenderKind(kind)), item(category, deadline)
    assert corrected(given, mail) == expected
    assert bool(misfit(given, mail)) == (expected != category)


@pytest.mark.parametrize(
    ("deadline", "kept"),
    [
        ("BY FRIDAY 5 pm", True),
        ('"by Friday, 5 pm."', True),
        ("by Fri", False),
        ("by Sunday", False),
        ("", False),
        ("...", False),
    ],
)
def test_a_deadline_must_be_in_the_email(deadline: str, kept: bool) -> None:
    found = quoted_deadline(item("urgent", deadline), email(SenderKind.PERSON))
    assert found == (deadline if kept else None)


@pytest.mark.parametrize(
    ("stated", "left_out", "doubts", "expected"),
    [
        ("high", 0, False, "high"),
        ("high", 3, False, "medium"),
        ("high", 82, False, "low"),
        ("low", 3, False, "low"),
        ("high", 0, True, "medium"),
    ],
)
def test_confidence_has_a_limit(stated: str, left_out: int, doubts: bool, expected: str) -> None:
    capped = cap_confidence(Confidence(stated), shown=10, left_out=left_out, doubts=doubts)
    assert capped == expected
