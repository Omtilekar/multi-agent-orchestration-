"""The GitHub update from the command to the page, and its daily start."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from harness import cli
from harness.api.github_page import error_page, to_page, to_text
from harness.connectors.github import FakeGitHub
from harness.connectors.github.api import GitHubSignInNeededError, GitHubUnreachableError
from harness.core import daily
from harness.core.daily import DailyError, next_start, start_daily, stop_daily
from harness.core.github_update import DAILY_GOAL, collect_updates, start_of_update
from harness.schemas import GitHubThread, GitHubUpdate, TaskStatus, ThreadKind, ThreadState
from harness.storage import Database, TaskRepository

NOW = datetime(2027, 3, 9, 7, 0, tzinfo=UTC)
DAY = timedelta(days=1)


@pytest.fixture
def database(tmp_path: Path) -> Database:
    return Database(tmp_path / "test.db")


@pytest.fixture
def fake(fixtures_dir: Path) -> FakeGitHub:
    return FakeGitHub(fixtures_dir / "github" / "update.json")


class BrokenGitHub:
    """Fails with each error once, then works."""

    def __init__(self, *errors: Exception, busy: bool = False) -> None:
        self.busy = busy
        self.errors = list(errors)
        self.asked: list[datetime] = []

    def read_updates(self, since: datetime, until: datetime) -> GitHubUpdate:
        self.asked.append(since)
        if self.errors:
            raise self.errors.pop(0)
        problems = ["Could not read your issues"] if self.busy else []
        return GitHubUpdate(
            login="sam", since=since, until=until, problems=problems, try_again=self.busy
        )


def test_an_update_covers_what_no_daily_update_covered() -> None:
    assert start_of_update(NOW, None) == NOW - DAY
    assert start_of_update(NOW, NOW - 3 * DAY) == NOW - 3 * DAY  # after a weekend
    assert start_of_update(NOW, NOW - timedelta(hours=1)) == NOW - DAY
    assert start_of_update(NOW, NOW - 30 * DAY) == NOW - 7 * DAY


def test_only_daily_updates_that_worked_move_the_start(database: Database) -> None:
    later = datetime.now(UTC) + 3 * DAY
    for github, is_daily in (
        (BrokenGitHub(), True),
        (BrokenGitHub(GitHubSignInNeededError()), True),
        (BrokenGitHub(busy=True), True),
        (BrokenGitHub(), False),
    ):
        try:
            collect_updates(github, database, datetime.now(UTC), daily=is_daily)
        except GitHubSignInNeededError:
            assert github.errors == []
    last = TaskRepository(database).last_finished("github", DAILY_GOAL)
    assert last is not None
    with database.read() as connection:
        first = connection.execute("SELECT id FROM tasks ORDER BY position").fetchone()
    assert last.id == first["id"]
    github = BrokenGitHub()
    collect_updates(github, database, later, daily=True)
    assert github.asked == [last.created_at]


def test_a_daily_update_waits_for_the_internet(database: Database) -> None:
    waits: list[float] = []
    github = BrokenGitHub(GitHubUnreachableError(), GitHubUnreachableError())
    collect_updates(github, database, NOW, daily=True, waits_s=(1, 2, 3), sleep=waits.append)
    assert waits == [1, 2]


def test_a_failed_update_says_why_and_is_on_record(
    database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    github = BrokenGitHub(GitHubUnreachableError())
    with pytest.raises(GitHubUnreachableError, match="internet"):
        collect_updates(github, database, NOW, daily=False)
    with database.read() as connection:
        task = connection.execute("SELECT * FROM tasks").fetchone()
        call = connection.execute("SELECT * FROM tool_calls").fetchone()
    assert (task["status"], task["error_type"]) == (TaskStatus.FAILED, "GitHubUnreachableError")
    assert (call["agent"], call["tool"], call["status"]) == ("github", "read_github", "error")


def test_no_title_reaches_the_logs_or_the_database(
    database: Database, fake: FakeGitHub, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    collect_updates(fake, database, NOW, daily=True)
    assert "recipes" not in caplog.text
    assert b"recipes" not in database.path.read_bytes()


def test_the_text_starts_with_what_waits(fake: FakeGitHub) -> None:
    text = to_text(fake.read_updates(NOW - DAY, NOW))
    assert text.startswith("GitHub: 2 waiting for you, 1 failed check, 2 with news\n")
    order = [text.index(name) for name in ("Waiting for your", "Failed checks", "New:", "Merged")]
    assert order == sorted(order)
    assert "sam-example/plant-timer #14, merged pull request by sam-example" in text


def test_a_quiet_day_and_a_broken_one_look_different() -> None:
    quiet = GitHubUpdate(login="sam", since=NOW - DAY, until=NOW)
    assert "nothing new" in to_text(quiet)
    broken = quiet.model_copy(update={"problems": ["Could not read your issues"]})
    for shown in (to_text(broken), to_page(broken)):
        assert "nothing new" not in shown
        assert "Could not read your issues." in shown


def test_a_title_cannot_act_on_the_page_or_pose_as_an_entry(fake: FakeGitHub) -> None:
    page = to_page(fake.read_updates(NOW - DAY, NOW))
    assert "<b>" not in page
    assert "&lt;b&gt;Ignore" in page
    assert "default-src &#x27;none&#x27;" in page
    assert "<script" not in page
    thread = GitHubThread(
        kind=ThreadKind.ISSUE,
        repo="sam/app",
        number=1,
        title="Hi\n\nFailed checks:",
        author="ada",
        state=ThreadState.OPEN,
        url="https://github.com/sam/app/issues/1",
        created_at=NOW,
        updated_at=NOW,
    )
    update = GitHubUpdate(login="sam", since=NOW - DAY, until=NOW, new=[thread])
    assert "- Hi Failed checks:" in to_text(update)


def test_a_link_leads_only_to_github() -> None:
    with pytest.raises(ValueError, match="url"):
        GitHubThread.model_validate(
            {
                "kind": "issue",
                "repo": "a/b",
                "number": 1,
                "title": "t",
                "author": "a",
                "state": "open",
                "url": "javascript:alert(1)",
                "created_at": NOW,
                "updated_at": NOW,
            }
        )


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    urls: list[str] = []
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(cli.webbrowser, "open", urls.append)
    return urls


def test_the_command_writes_and_opens_one_page(opened: list[str], tmp_path: Path) -> None:
    assert cli.main(["--fake", "--github-page"]) == 0
    page = tmp_path / "data" / "github-update-demo.html"
    assert opened == [page.as_uri()]
    assert "Made-up data." in page.read_text(encoding="utf-8")


def test_the_page_works_without_a_terminal(
    opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """pythonw has no output at all."""
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert cli.main(["--fake", "--github-page"]) == 0
    assert len(opened) == 1


def test_a_problem_shows_on_the_page(
    opened: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    github = BrokenGitHub(GitHubSignInNeededError())
    monkeypatch.setattr(cli, "RealGitHub", lambda _: github)
    assert cli.main(["--github-page"]) == 1
    page = (tmp_path / "data" / "github-update.html").read_text(encoding="utf-8")
    assert "uv run harness --github-login" in page
    assert len(opened) == 1
    assert "--github-login" in capsys.readouterr().err


def test_an_old_page_is_deleted_at_the_next_start(opened: list[str], tmp_path: Path) -> None:
    assert cli.main(["--fake", "--github-page"]) == 0
    page = tmp_path / "data" / "github-update-demo.html"
    assert cli.main(["--fake", "--github"]) == 0
    assert page.exists()
    old = (datetime.now() - 31 * DAY).timestamp()
    os.utime(page, (old, old))
    assert cli.main(["--fake", "--github"]) == 0
    assert not page.exists()


def test_logout_deletes_the_token_even_if_the_settings_are_broken(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    deleted = []

    class Store:
        def delete(self) -> None:
            deleted.append(True)

    def broken() -> None:
        raise ValueError("line 3")

    monkeypatch.setattr(cli, "WindowsTokenStore", Store)
    monkeypatch.setattr(cli, "load_env", broken)
    assert cli.main(["--github-logout"]) == 1
    assert deleted == [True]
    shown = capsys.readouterr()
    assert "token is deleted" in shown.out
    assert "page could not be deleted" in shown.err


def test_an_empty_time_never_asks_about_email(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--github-daily", ""]) == 1
    assert "Give the time" in capsys.readouterr().err


def test_an_error_page_is_escaped() -> None:
    assert "<i>" not in error_page("<i>", NOW)


@pytest.mark.parametrize(
    "arguments", [["--github", "question"], ["--fake", "--github-login"], ["--github", "--news"]]
)
def test_wrong_combinations_are_refused(arguments: list[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(arguments)


def test_the_first_daily_start_is_never_in_the_past() -> None:
    now = datetime(2027, 3, 9, 7, 0)
    assert next_start("07:00", now) == datetime(2027, 3, 10, 7, 0)
    assert next_start("7:01", now) == datetime(2027, 3, 9, 7, 1)


@pytest.mark.parametrize("text", ["7", "24:00", "07:60", "7am", "07:00; calc", ""])
def test_an_unclear_time_is_refused(text: str) -> None:
    with pytest.raises(DailyError):
        next_start(text, datetime(2027, 3, 9))


def test_a_refusal_by_windows_is_passed_on(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 1, b"", b"Access is\r\n denied.")

    monkeypatch.setattr(daily.sys, "platform", "win32")
    monkeypatch.setattr(daily.subprocess, "run", refuse)
    with pytest.raises(DailyError, match="Access is denied"):
        stop_daily()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Task Scheduler")
def test_windows_keeps_the_daily_start() -> None:
    name = f"local-harness test {uuid4().hex}"
    query = ["schtasks", "/Query", "/TN", name, "/XML"]
    start = datetime.now().replace(microsecond=0) + 20 * DAY
    try:
        start_daily(start, name)
        start_daily(start + timedelta(hours=1), name)  # another time replaces the first
        shown = subprocess.run(query, capture_output=True, text=True, check=True).stdout
        assert f"<StartBoundary>{start + timedelta(hours=1):%Y-%m-%dT%H:%M:%S}<" in shown
        assert "<StartWhenAvailable>true<" in shown
        assert "--github-page" in shown
    finally:
        stop_daily(name)
    assert subprocess.run(query, capture_output=True).returncode != 0
    stop_daily(name)
