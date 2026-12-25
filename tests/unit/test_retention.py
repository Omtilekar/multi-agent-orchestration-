"""Deleting old rows: the setting, the cutoff, and that deleted text really leaves the file."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from freezegun import freeze_time

from harness.core.retention import delete_old_records, retention_days
from harness.core.task_board import TaskBoard
from harness.schemas import (
    CriticFlag,
    CriticFlagKind,
    ModelCallRecord,
    ModelCallStatus,
    Task,
    TaskStatus,
    ToolCallRecord,
    ToolCallStatus,
)
from harness.storage import AuditRepository, Database, TaskRepository

NOW = datetime(2027, 3, 9, 14, 30, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=30)
SECOND = timedelta(seconds=1)
SECRET = "goal-fixture-7be1"  # noqa: S105


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "harness.db"


@pytest.fixture
def database(path: Path) -> Database:
    return Database(path)


@pytest.fixture
def audit(database: Database) -> AuditRepository:
    return AuditRepository(database)


@pytest.fixture
def tasks(database: Database) -> TaskRepository:
    return TaskRepository(database)


def add_one_of_each(
    audit: AuditRepository, tasks: TaskRepository, run_id: str, moment: datetime, text: str = "t"
) -> None:
    audit.record(
        ModelCallRecord(
            run_id=run_id,
            model="m",
            status=ModelCallStatus.OK,
            queue_wait_s=0,
            duration_s=0,
            finished_at=moment,
        )
    )
    audit.record_tool_call(
        ToolCallRecord(
            run_id=run_id,
            agent="email",
            tool="t",
            status=ToolCallStatus.OK,
            duration_s=0,
            args=text,
            finished_at=moment,
        )
    )
    tasks.add(Task(run_id=run_id, agent="email", goal=text, created_at=moment))
    audit.record_critic_flag(
        CriticFlag(run_id=run_id, kind=CriticFlagKind.MISTAKE, detail=text, created_at=moment)
    )


def rows(audit: AuditRepository, tasks: TaskRepository, run_id: str) -> int:
    return len([*audit.model_calls(run_id), *audit.tool_calls(run_id), *tasks.for_run(run_id)])


@freeze_time(NOW)
def test_only_rows_older_than_the_limit_are_deleted(
    database: Database, audit: AuditRepository, tasks: TaskRepository
) -> None:
    add_one_of_each(audit, tasks, "old", CUTOFF - SECOND)
    add_one_of_each(audit, tasks, "kept", CUTOFF + SECOND)
    assert delete_old_records(database, days=30) == 4
    assert rows(audit, tasks, "old") == 0
    assert rows(audit, tasks, "kept") == 3
    assert delete_old_records(database, days=30) == 0


@freeze_time(NOW)
@pytest.mark.parametrize("hours", [-11, 13])
def test_times_with_another_offset_are_compared_correctly(
    audit: AuditRepository, tasks: TaskRepository, database: Database, hours: int
) -> None:
    zone = timezone(timedelta(hours=hours))
    add_one_of_each(audit, tasks, "old", (CUTOFF - SECOND).astimezone(zone))
    add_one_of_each(audit, tasks, "kept", (CUTOFF + SECOND).astimezone(zone))
    delete_old_records(database, days=30)
    assert (rows(audit, tasks, "old"), rows(audit, tasks, "kept")) == (0, 3)


@freeze_time(NOW)
def test_a_task_left_running_by_a_crash_is_deleted_too(
    database: Database, tasks: TaskRepository
) -> None:
    moment = CUTOFF - SECOND
    tasks.add(
        Task(
            run_id="r",
            agent="email",
            goal="g",
            status=TaskStatus.RUNNING,
            created_at=moment,
            started_at=moment,
        )
    )
    assert delete_old_records(database, days=30) == 1


def test_deleted_text_is_gone_from_the_file(
    database: Database,
    audit: AuditRepository,
    tasks: TaskRepository,
    path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tasks of many sizes that change status, because SQLite then leaves copies in odd places."""
    connect = sqlite3.connect

    def without_secure_delete(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        """Some builds of SQLite turn it on by default, which would hide most leftovers."""
        connection = connect(*args, **kwargs)
        connection.execute("PRAGMA secure_delete = OFF")
        return connection

    monkeypatch.setattr(sqlite3, "connect", without_secure_delete)
    board = TaskBoard(tasks)
    for number in range(60):
        age = timedelta(days=40 if number % 3 else 1)
        with freeze_time(NOW - age):
            text = f"{SECRET if number % 3 else 'kept'} " * (number + 1)
            add_one_of_each(audit, tasks, "r", NOW - age, text[:1000])
            task = board.add("r", "email", text[:1000])
            board.start(task.id)
            board.finish(task.id, TaskStatus.DONE)
    assert SECRET.encode() in path.read_bytes()
    with freeze_time(NOW):
        assert delete_old_records(database, days=30) == 200
    assert rows(audit, tasks, "r") == 80
    for file in path.parent.iterdir():
        assert SECRET.encode() not in file.read_bytes()


@pytest.mark.parametrize(
    ("env", "days"),
    [
        ({}, 30),
        ({"HARNESS_RETENTION_DAYS": ""}, 30),
        ({"HARNESS_RETENTION_DAYS": "7"}, 7),
    ],
)
def test_setting(env: dict[str, str], days: int) -> None:
    assert retention_days(env) == days


@pytest.mark.parametrize("value", ["0", "-1", "3651", "1.5", "a week", "٣"])
def test_a_wrong_setting_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="HARNESS_RETENTION_DAYS must be"):
        retention_days({"HARNESS_RETENTION_DAYS": value})
