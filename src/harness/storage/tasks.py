"""Task rows. The rules for moving a task live in `harness.core.task_board`."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from harness.schemas import Task, TaskStatus
from harness.storage.database import Database


class TaskRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, task: Task) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO tasks (id, run_id, agent, goal, status, error_type,
                    created_at, started_at, finished_at)
                VALUES (:id, :run_id, :agent, :goal, :status, :error_type,
                    :created_at, :started_at, :finished_at)
                """,
                task.model_dump(mode="json"),
            )

    def update(self, task: Task, expected: TaskStatus) -> bool:
        """Save the task's progress if its stored status is still `expected`, else return False."""
        with self._database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks SET status = :status, error_type = :error_type,
                    started_at = :started_at, finished_at = :finished_at
                WHERE id = :id AND status = :expected
                """,
                {**task.model_dump(mode="json"), "expected": expected.value},
            )
            return cursor.rowcount == 1

    def delete_before(self, cutoff: datetime) -> int:
        """Delete the tasks created before `cutoff`, whatever their status: one that is still running
        after that long was left behind by a crash. Returns how many."""
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM tasks WHERE datetime(created_at) < datetime(?)", (cutoff.isoformat(),)
            ).rowcount

    def get(self, task_id: str) -> Task | None:
        with self._database.transaction() as connection:
            row = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return to_task(row) if row else None

    def last_finished(self, agent: str, goal: str) -> Task | None:
        """The newest task with this agent and goal that ended with a result and no error."""
        with self._database.transaction() as connection:
            row = connection.execute(
                """
                SELECT * FROM tasks WHERE agent = ? AND goal = ? AND status IN (?, ?)
                    AND error_type IS NULL
                ORDER BY position DESC LIMIT 1
                """,
                (agent, goal, TaskStatus.DONE.value, TaskStatus.PARTIAL.value),
            ).fetchone()
        return to_task(row) if row else None

    def for_run(self, run_id: str) -> list[Task]:
        """The run's tasks, in the order they were added."""
        with self._database.transaction() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE run_id = ? ORDER BY position", (run_id,)
            ).fetchall()
        return [to_task(row) for row in rows]


def to_task(row: sqlite3.Row) -> Task:
    values = dict(row)
    del values["position"]
    return Task.model_validate(values)
