"""Reading past runs: what is found, in which order, and that reading cannot change anything."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from freezegun import freeze_time
from history_data import MadeUpHistory

from harness.schemas import CriticFlagKind, RunStatus, TaskStatus, ToolCallStatus
from harness.storage import HistoryRepository, Search
from harness.storage.history import PAGE_SIZE, readable_args

NOW = datetime(2027, 3, 9, 14, 30, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
WEEK_AGO = NOW - timedelta(days=7)


@pytest.fixture
def made_up(tmp_path: Path) -> MadeUpHistory:
    return MadeUpHistory(tmp_path / "harness.db")


@pytest.fixture
def history(made_up: MadeUpHistory) -> HistoryRepository:
    return HistoryRepository(made_up.database)


def found(history: HistoryRepository, words: str) -> list[str]:
    return [run.run_id for run in history.runs(Search(words)).entries]


def test_every_run_and_tool_call_of_the_period_is_listed(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    for number in range(120):
        moment = WEEK_AGO + (number + 1) * timedelta(hours=1)
        made_up.task(f"run-{number}", moment)
        made_up.tool(f"run-{number}", moment, args=json.dumps({"n": number}))
    made_up.task("too-old", WEEK_AGO - MINUTE)
    made_up.tool("too-old", WEEK_AGO - MINUTE)

    search = Search(since=WEEK_AGO)
    runs = [history.runs(search, page) for page in (1, 2, 3)]
    assert [entry.run_id for page in runs for entry in page.entries] == [
        f"run-{number}" for number in reversed(range(120))
    ]
    assert (runs[0].total, runs[0].pages, len(runs[0].entries)) == (120, 3, PAGE_SIZE)
    calls = [entry.args for page in (1, 2, 3) for entry in history.calls(search, page).entries]
    assert calls == [json.dumps({"n": number}) for number in reversed(range(120))]


def test_a_page_that_does_not_exist_becomes_the_last_one(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    assert history.runs(Search(), 9).number == 1
    for _ in range(PAGE_SIZE + 1):
        made_up.task("r", NOW)
    assert (history.tasks(Search(), 9).number, history.tasks(Search(), -1).number) == (2, 1)


def test_a_summary_covers_all_records_of_the_run(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.task("r", NOW, "Write it", agent="email", seconds=9)
    made_up.task("r", NOW + MINUTE, "Check it", agent="critic", seconds=9)
    made_up.task("r", NOW + MINUTE, "Again", agent="email", seconds=9)
    made_up.tool("r", NOW + MINUTE)
    made_up.model("r", NOW + MINUTE)
    made_up.flag("r", NOW + 2 * MINUTE)
    run = history.run("r")
    assert run is not None
    assert (run.goal, run.agents) == ("Write it", ["email", "critic"])
    assert (run.tool_calls, run.model_calls, run.flags) == (1, 1, 1)
    assert (run.started_at, run.ended_at) == (NOW, NOW + 2 * MINUTE)
    assert history.run("other") is None


@freeze_time(NOW)
@pytest.mark.parametrize(
    ("statuses", "minutes_ago", "expected"),
    [
        (["done", "done"], 5, RunStatus.DONE),
        (["done", "partial"], 5, RunStatus.PARTIAL),
        (["partial", "failed"], 5, RunStatus.FAILED),
        (["cancelled", "done"], 5, RunStatus.CANCELLED),
        (["done", "running"], 5, RunStatus.RUNNING),
        (["done", "running"], 90, RunStatus.UNFINISHED),
    ],
)
def test_the_status_of_a_run_comes_from_its_tasks(
    made_up: MadeUpHistory,
    history: HistoryRepository,
    statuses: list[str],
    minutes_ago: int,
    expected: RunStatus,
) -> None:
    for status in statuses:
        made_up.task("r", NOW - minutes_ago * MINUTE, status=TaskStatus(status))
    made_up.tool("r", NOW - minutes_ago * MINUTE, status=ToolCallStatus.ERROR)
    run = history.run("r")
    assert run is not None
    assert run.status is expected
    assert history.runs(Search(status=expected)).total == 1
    assert history.runs(Search(status="queued")).total == 0


def test_a_run_without_tasks_is_listed_too(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.tool("news", NOW, agent="news", tool="list_headlines")
    made_up.tool("broken", NOW, status=ToolCallStatus.ERROR)
    runs = {run.run_id: run for run in history.runs(Search()).entries}
    assert (runs["news"].goal, runs["news"].status) == (None, RunStatus.DONE)
    assert runs["broken"].status is RunStatus.FAILED


def test_a_call_outside_any_run_is_in_the_audit_log(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.tool(None, NOW)
    assert history.calls(Search()).total == 1
    assert history.runs(Search()).total == 0


def test_a_run_is_found_by_the_words_of_any_of_its_records(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.task("one", NOW, "Did the school write?")
    made_up.tool("one", NOW, args=json.dumps({"words": ["ÉCOLE", "50%"]}))
    made_up.task("two", NOW - MINUTE, "Anything urgent?", error_type="GmailBusyError")
    made_up.flag("two", NOW, email_id="mail-77")
    assert found(history, "SCHOOL write") == ["one"]
    assert found(history, "école") == ["one"]
    assert found(history, "50%") == ["one"]
    assert found(history, "gmailbusy") == ["two"]
    assert found(history, "mail-77") == ["two"]
    assert found(history, "%") == ["one"], "a wildcard of SQL is an ordinary character"
    assert found(history, "school urgent") == []
    assert found(history, "") == ["one", "two"]


def test_calls_are_found_by_tool_model_and_status(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.tool("r", NOW, status=ToolCallStatus.ERROR, error_type="GmailBusyError")
    made_up.model("r", NOW + MINUTE)
    assert [call.kind for call in history.calls(Search()).entries] == ["model", "tool"]
    assert [call.kind for call in history.run_calls("r")] == ["tool", "model"]
    assert history.calls(Search("bonsai")).entries[0].prompt_tokens == 2814
    assert history.calls(Search(status="error")).entries[0].error_type == "GmailBusyError"


def test_a_flag_names_the_email_if_the_run_saved_a_briefing(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.briefing("saved", NOW, "Kim Lee <kim@x.example>", "Invoice 77")
    made_up.flag("saved", NOW)
    made_up.flag("question", NOW)
    made_up.flag("question", NOW, CriticFlagKind.MISTAKE, "Draft 1: too long", None)
    [entry] = history.flags(Search("kim invoice")).entries
    assert entry.email is not None
    assert (entry.flag.run_id, entry.email.subject) == ("saved", "Invoice 77")
    assert [entry.email for entry in history.run_flags("question")] == [None, None]
    assert history.flags(Search(status="mistake")).total == 1
    assert history.flags(Search(since=NOW + MINUTE)).total == 0


def test_a_briefing_of_an_older_version_does_not_break_the_flags(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.flag("r", NOW)
    with made_up.database.transaction() as connection:
        connection.execute("INSERT INTO briefings VALUES ('2027-03-09', '2027-03-09', '{}')")
    assert history.flags(Search()).total == 1


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ('{"q": "caf\\u00e9"}', '{"q": "café"}'),
        ('{"q": "\\ud83d\\ude00"}', '{"q": "😀"}'),
        ('{"q": "\\ud83d', '{"q": "?'),
        ('{"q": "\\u00', '{"q": "\\u00'),
        ('{"q": "a\\u0022b"}', '{"q": "a"b"}'),
    ],
)
def test_letters_in_arguments_are_readable_even_if_cut(stored: str, shown: str) -> None:
    assert readable_args(stored) == shown


def test_reading_cannot_write(made_up: MadeUpHistory) -> None:
    with (
        made_up.database.read() as connection,
        pytest.raises(sqlite3.OperationalError, match="readonly"),
    ):
        connection.execute("DELETE FROM tasks")


def test_reading_works_while_another_process_writes(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.task("r", NOW)
    with made_up.database.transaction() as connection:
        connection.execute("DELETE FROM tasks")
        assert history.tasks(Search()).total == 1
    assert history.tasks(Search()).total == 0


def test_totals_count_each_run_and_email_once(
    made_up: MadeUpHistory, history: HistoryRepository
) -> None:
    made_up.task("old", NOW - timedelta(days=9))
    made_up.task("a", NOW)
    made_up.task("a", NOW, status=TaskStatus.FAILED)
    made_up.task("b", NOW)
    made_up.tool("a", NOW)
    made_up.flag("a", NOW)
    made_up.flag("b", NOW)
    totals = history.totals(NOW - timedelta(days=7))
    assert (totals.runs, totals.tool_calls, totals.model_calls, totals.withheld) == (2, 1, 0, 1)
    assert [(day.runs, day.failed) for day in totals.days] == [(2, 1)]


def test_agents_at_work_come_first_and_old_tasks_do_not_count(tmp_path: Path) -> None:
    made_up, now = MadeUpHistory(tmp_path / "harness.db"), datetime.now(UTC)
    minute = timedelta(minutes=1)
    made_up.task("old", now - timedelta(days=9), agent="news")
    made_up.task("a", now - 9 * minute, agent="email", seconds=10)
    made_up.task("b", now - 8 * minute, agent="email", seconds=20)
    made_up.task("c", now - 7 * minute, agent="email", seconds=500, status=TaskStatus.FAILED)
    made_up.task("d", now - 200 * minute, agent="planner", status=TaskStatus.RUNNING)
    made_up.task("e", now - 6 * minute, agent="critic", status=TaskStatus.RUNNING)
    made_up.task("f", now - 5 * minute, agent="critic", seconds=30)

    found = HistoryRepository(made_up.database).agents(now - timedelta(days=7))

    assert [agent.agent for agent in found] == ["critic", "email", "planner"]
    critic, email, planner = found
    assert (critic.status, critic.run_id, critic.tasks) == ("running", "e", 2)
    assert (email.status, email.run_id, email.failed) == ("failed", "c", 1)
    assert email.average_s == pytest.approx(15, abs=0.01)
    assert (planner.status, planner.failed, planner.average_s) == ("unfinished", 1, None)
