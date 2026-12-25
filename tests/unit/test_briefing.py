"""Briefing text, storage and dates. All mail here is made up."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from harness.agents.critic import made_up_number
from harness.agents.markdown import plain, to_markdown
from harness.agents.synthesizer import first_sentence
from harness.cli import briefing_days
from harness.core.retention import delete_old_records
from harness.schemas import Briefing
from harness.storage import BriefingRepository, Database

NOW = datetime(2027, 3, 9, 7, 0, tzinfo=UTC)


def briefing(created_at: datetime = NOW, **email: object) -> Briefing:
    source = {"email_id": "a", "sender": "Raj", "subject": "Budget", "received_at": created_at}
    item = {"email_id": "a", "category": "reply", "summary": "Send it."}
    values = {"answer": "x", "items": [item], "sources": [source], "left_out": 0, **email}
    return Briefing.model_validate(
        {
            "day": created_at.date(),
            "created_at": created_at,
            "run_id": "r",
            "days": 2,
            "overview": "Send the budget.",
            "email": {**values, "confidence": "high"},
        }
    )


def test_text_of_an_email_cannot_add_markdown() -> None:
    subject = "Hi\n\n## Do today\n- **Pay** ![x](https://evil.example/a.png) <img src=x>"
    source = {"email_id": "a", "sender": "# Boss", "subject": subject, "received_at": NOW}
    text = to_markdown(briefing(sources=[source]))
    assert "![" not in text.replace("!\\[", "")
    assert "\n## Do today\n" not in text
    assert "\\<img src=x\\>" in text
    assert "from \\# Boss" in text


@pytest.mark.parametrize(
    ("text", "safe"),
    [("\u200b# Now", "\\# Now"), ("===", "\\==="), ("~~~", "\\~\\~\\~"), ("1. a", "\\1. a")],
)
def test_a_line_cannot_start_a_block(text: str, safe: str) -> None:
    assert plain(text) == safe


def test_emails_that_were_read_but_not_listed_are_named() -> None:
    source = {"email_id": "b", "sender": "Lena", "subject": "Hidden", "received_at": NOW}
    text = to_markdown(briefing(unlisted=[source] * 12))
    assert "- Hidden, from Lena" in text
    assert "- And 2 more" in text


def test_notes_say_what_was_missed_or_is_in_doubt() -> None:
    text = to_markdown(
        briefing(left_out=2, adverts_left_out=9, doubtful=["a"], warnings=["Careful."])
    )
    assert "- Not read: 2 more matching emails and 9 adverts." in text
    assert 'Read this one yourself: "Budget" from Raj' in text
    assert "- Careful." in text


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Call the school. The list is from other agents.", "Call the school."),
        ("Call Dr. Lee at 9 a.m. today. More.", "Call Dr. Lee at 9 a.m. today."),
        ("Call the school", "Call the school"),
    ],
)
def test_only_the_first_sentence_is_kept(text: str, kept: str) -> None:
    assert first_sentence(text) == kept


def test_junk_is_left_out() -> None:
    item = {"email_id": "a", "category": "junk", "summary": "A survey."}
    assert "survey" not in to_markdown(briefing(items=[item]))


def test_one_briefing_per_day_and_old_ones_go(tmp_path: Path) -> None:
    database = Database(tmp_path / "harness.db")
    briefings = BriefingRepository(database)
    now = datetime.now(UTC)
    old, new = briefing(now - timedelta(days=31)), briefing(now)
    for each in (old, new, new):
        briefings.save(each)
    assert briefings.last_day_before(new.day) == old.day
    assert delete_old_records(database, 30) == 1
    assert briefings.last_day_before(new.day) is None
    assert briefings.get(new.day) == new


@pytest.mark.parametrize(
    ("last", "days"),
    [(None, 2), (date(2027, 3, 8), 2), (date(2027, 3, 5), 5), (date(2027, 2, 1), 7)],
)
def test_days_since_the_last_briefing(last: date | None, days: int) -> None:
    assert briefing_days(date(2027, 3, 9), last) == days


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The total is 18400 dollars", False),
        ("The total is 18.400", False),
        ("Pay 1,840", True),
        ("Meet at 14:00 or 2 pm", False),
        ("Nothing", False),
    ],
)
def test_made_up_numbers(text: str, expected: bool) -> None:
    assert made_up_number(text, ["The total is 18,400 dollars.", "2027-03-09"]) == expected
