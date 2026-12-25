"""Pop-ups: when they stay away, whom the user means, and the script for Windows."""

from __future__ import annotations

import sys
from datetime import UTC, datetime

import pytest

from harness import notifications
from harness.api.home.notices import is_quiet
from harness.api.home.pages import is_important
from harness.notifications import NotificationError, notify
from harness.schemas import HomeSettings


@pytest.mark.parametrize(
    ("start", "end", "quiet"),
    [(22, 7, {22, 23, 0, 6}), (13, 15, {13, 14}), (8, 8, set())],
)
def test_quiet_hours(start: int, end: int, quiet: set[int]) -> None:
    settings = HomeSettings(quiet_from=start, quiet_to=end)
    hours = (6, 7, 8, 12, 13, 14, 15, 21, 22, 23, 0)
    day = datetime(2027, 1, 12, 0, 59, tzinfo=UTC)
    assert {hour for hour in hours if is_quiet(settings, day.replace(hour=hour))} == quiet


@pytest.mark.parametrize(
    ("sender", "person", "expected"),
    [
        ("Ada Lovelace <ada@uni.example>", "ada lovelace", True),
        ("Lovelace, Ada <ada@uni.example>", "Ada Lovelace", True),
        ("Adam Lovelace <adam@uni.example>", "Ada", False),
        ("Ada <ada@uni.example>", "ADA@uni.example", True),
        ("ada@uni.example <x@evil.example>", "ada@uni.example", False),
        ("Ada <ada@uni.example>", "@uni.example", True),
        ("Ada <ada@uni.example.evil.example>", "@uni.example", False),
        ("Ada <ada@uni.example>", "uni", False),
        ("Lena Vogel", "Lena", True),
        ("Lena", "...", False),
        ("Lovelace, Ada <ada@uni.example>", "ada@uni.example", True),
        ("Ada <ada@uni.example> <x@evil.example>", "ada@uni.example", False),
        ("ada@uni.example <x@evil.example>", "uni", False),
        ("x@uni.example", "uni", False),
        ("x@uni.example", "x@uni.example", True),
    ],
)
def test_whom_the_user_means(sender: str, person: str, expected: bool) -> None:
    assert is_important(sender, [person]) is expected


@pytest.mark.skipif(sys.platform == "win32", reason="would show a pop-up")
def test_pop_ups_need_windows() -> None:
    with pytest.raises(NotificationError, match="Windows only"):
        notify("a", "b")


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_windows_accepts_the_pop_up() -> None:
    """All but the last step, so that no test run pops up on the user's screen."""
    text = 'From <b>Ada</b> & "Lena" $env:PATH'
    notifications._run(notifications._PREPARE, "Test", text, "http://127.0.0.1:1/")
    check = "if ($texts.Item(1).InnerText -ne $env:HARNESS_NOTICE_TEXT) { exit 1 }"
    notifications._run(notifications._PREPARE + check, "Test", text, "")
    with pytest.raises(NotificationError):
        notifications._run(notifications._PREPARE + "exit 1", "Test", text, "")
