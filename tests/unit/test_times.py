"""Finding days and times in the text of an email. Everything is made up."""

from __future__ import annotations

import sys
import time as clock
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from harness.core.times import MAX_TIMES, find_times, own_text


@pytest.fixture(autouse=True)
def new_york(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Windows has no `tzset`: there, the tests run in the zone of the PC."""
    if sys.platform != "win32":
        monkeypatch.setenv("TZ", "America/New_York")
        clock.tzset()
    yield
    if sys.platform != "win32":
        monkeypatch.undo()
        clock.tzset()


def local(*parts: int) -> datetime:
    return datetime(*parts).astimezone()  # type: ignore[arg-type]


def starts(text: str, received: datetime | None = None, subject: str = "") -> list[str]:
    received = received or local(2027, 1, 6, 9)  # a Wednesday
    found = find_times(subject, text, received, received)
    return [f"{f.starts_at:%m-%d %H:%M}-{f.ends_at:%H:%M}" for f in found]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Can we meet tomorrow at 3 pm?", ["01-07 15:00-16:00"]),
        ("How about Friday at 10:30am?", ["01-08 10:30-11:30"]),
        ("next Monday from 14:00 to 14:30", ["01-11 14:00-14:30"]),
        ("next Friday 2-3 pm", ["01-15 14:00-15:00"]),
        ("Thursday, January 14, 2027 at 11 a.m.", ["01-14 11:00-12:00"]),
        ("on the 14th of January at noon", ["01-14 12:00-13:00"]),
        ("14 Jan, 11-1pm", ["01-14 11:00-13:00"]),
        ("Date: 2027-01-14\nTime: 09:15 - 10:00", ["01-14 09:15-10:00"]),
        ("2027-01-14T09:15", ["01-14 09:15-10:15"]),
        ("1/14 at 4pm", ["01-14 16:00-17:00"]),
        ("14.01.2027 um 16:00", ["01-14 16:00-17:00"]),
        ("Thu the 14th at 5", ["01-14 17:00-18:00"]),
        ("3 pm on Thursday or 4 pm on Friday", ["01-07 15:00-16:00", "01-08 16:00-17:00"]),
        ("Thursday 3 pm, Friday 4 pm", ["01-07 15:00-16:00", "01-08 16:00-17:00"]),
        ("Friday at 10 am or 2 pm", ["01-08 10:00-11:00", "01-08 14:00-15:00"]),
        ("Are you free Friday? I could do 1 pm.", ["01-08 13:00-14:00"]),
        ("between 2 and 3 pm on Friday", ["01-08 14:00-15:00"]),
        ("3 PM Tuesday works", ["01-12 15:00-16:00"]),
        ("the day after tomorrow at 9:00", ["01-08 09:00-10:00"]),
        ("the 3rd at 2 pm", ["02-03 14:00-15:00"]),
        ("tonight 7:30pm", ["01-06 19:30-20:30"]),
        ("Friday 11pm-1am", ["01-08 23:00-01:00"]),
        ("Friday 3pm Mountain View office", ["01-08 15:00-16:00"]),
        ("Friday 10:00 Central Station", ["01-08 10:00-11:00"]),
    ],
)
def test_the_day_and_the_time_are_worked_out(text: str, expected: list[str]) -> None:
    assert starts(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "See you soon, maybe next week.",
        "Friday works for me.",
        "The meeting at 3 pm was good.",
        "We are open 24/7, call at 3 pm",
        "yesterday at 3 pm, January 4 at 3 pm",
        "It costs $4.50 on Friday",
        "On Friday, look at 5 places",
        "We sat at 3 tables and the sun was out",
        "February 31 at 3 pm",
        "Version 1.2.2027.4 at 25:00",
        "99/99 at 3 pm",
    ],
)
def test_other_text_is_no_time(text: str) -> None:
    assert starts(text) == []


def test_a_date_without_a_year_is_the_closest_one() -> None:
    december = local(2026, 12, 28, 9)
    assert starts("January 5 at 3 pm", december) == ["01-05 15:00-16:00"]
    assert starts("December 5 at 3 pm", december) == []


def test_the_day_counts_from_when_the_email_came() -> None:
    [found] = find_times("", "tomorrow at 3 pm", local(2027, 1, 5, 22), local(2027, 1, 6, 9))
    assert found.starts_at == local(2027, 1, 6, 15)
    assert find_times("", "tomorrow at 3 pm", local(2027, 1, 4, 22), local(2027, 1, 6, 9)) == []


@pytest.mark.parametrize(
    ("text", "doubt"),
    [
        ("next Friday at 3 pm", '"next Friday" can also mean Friday, January 8.'),
        ("Friday at 3", "morning or afternoon"),
        ("2/3 at 3 pm", "2/3 was read as month and day."),
        ("Monday, January 14 at 3 pm", "January 14 is a Thursday"),
        ("next Monday at 3 pm", None),
        ("Wed 2/3 at 15:00", None),
    ],
)
def test_what_is_not_certain_is_said(text: str, doubt: str | None) -> None:
    [found] = find_times("", text, local(2027, 1, 6, 9), local(2027, 1, 6, 9))
    assert (doubt in (found.doubt or "")) if doubt else found.doubt is None


@pytest.mark.skipif(sys.platform == "win32", reason="needs a known time zone")
def test_time_zones() -> None:
    received = local(2027, 1, 6, 9)
    [found] = find_times("", "Friday at 3 pm PST", received, received)
    assert found.starts_at == local(2027, 1, 8, 18)
    assert found.quote == "Friday at 3 pm PST" and "another time zone" in (found.doubt or "")
    [found] = find_times("", "Friday at 3 pm (EST)", received, received)
    assert found.starts_at == local(2027, 1, 8, 15) and found.doubt is None
    [found] = find_times("", "Friday at 9:00 CET", received, received)
    assert found.starts_at == local(2027, 1, 8, 3)


@pytest.mark.skipif(sys.platform == "win32", reason="needs a known time zone")
def test_summer_time_is_that_of_the_day_itself() -> None:
    received = local(2027, 3, 10, 9)  # the clocks change on March 14
    [found] = find_times("", "March 16 at 3 pm", received, received)
    assert found.starts_at.isoformat() == "2027-03-16T15:00:00-04:00"


def test_older_emails_below_an_answer_do_not_count() -> None:
    text = "Fine!\n\nOn Tue, Jan 5, 2027 at 3:04 PM Tom Becker\n<tom@x.example> wrote:\n> Friday at 3 pm?"
    assert own_text(text).strip() == "Fine!"
    assert starts("> Friday at 3 pm?\nYes") == []
    assert starts("Ok\n-----Original Message-----\nFriday at 3 pm") == []


def test_the_subject_counts_and_a_time_is_listed_once() -> None:
    assert starts("See you Friday at 3 pm!", subject="Call Friday 3pm") == ["01-08 15:00-16:00"]


def test_a_long_list_of_times_is_cut_and_fast() -> None:
    assert len(starts("\n".join(f"Friday at {h}:{m}0" for h in range(10, 20) for m in range(6)))) == (
        MAX_TIMES
    )  # fmt: skip
    began = clock.perf_counter()
    for text in (
        "1" * 50_000,
        "at 1 " * 10_000,
        "Friday " * 7000,
        "On " * 20_000,
        " \n" * 20_000,
        "From:\n" * 9000,
    ):
        starts(text)
    assert clock.perf_counter() - began < 5


@pytest.mark.parametrize(
    ("words", "utc"),
    [
        ("3pm (GMT-05:00)", 20),
        ("3pm GMT+2", 13),
        ("15:00 UTC+5:30", 9.5),
        ("2027-01-08T14:00:00Z", 14),
        ("2027-01-08T14:00+01:00", 13),
        ("2027-01-08T14:00:00.000-0500", 19),
    ],
)
def test_offsets_are_used(words: str, utc: float) -> None:
    received = local(2027, 1, 6, 9)
    text = words if words.startswith("2027") else f"Friday, January 8 at {words}"
    [found] = find_times("", text, received, received)
    assert found.starts_at == datetime(2027, 1, 8, tzinfo=UTC) + timedelta(hours=utc)
