"""The task board: which agent is doing what in a run, and how it ended."""

from __future__ import annotations

from datetime import UTC, datetime

from harness.schemas import Task, TaskStatus
from harness.storage import TaskRepository

_NEXT = {
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {
        TaskStatus.DONE,
        TaskStatus.PARTIAL,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    },
}


class TaskStateError(Exception):
    """The task does not exist, or cannot move to that status from the one it has."""


class TaskBoard:
    def __init__(self, tasks: TaskRepository) -> None:
        self._tasks = tasks

    def add(self, run_id: str, agent: str, goal: str) -> Task:
        task = Task(run_id=run_id, agent=agent, goal=goal)
        self._tasks.add(task)
        return task

    def start(self, task_id: str) -> Task:
        """Claim a queued task. If two callers try, only one succeeds."""
        return self._move(task_id, TaskStatus.RUNNING, started_at=datetime.now(UTC))

    def finish(self, task_id: str, status: TaskStatus, error_type: str | None = None) -> Task:
        """End a task. Pass an exception's class name, not its message."""
        if status in _NEXT:
            raise ValueError(f"{status} does not end a task")
        return self._move(task_id, status, finished_at=datetime.now(UTC), error_type=error_type)

    def for_run(self, run_id: str) -> list[Task]:
        return self._tasks.for_run(run_id)

    def _move(self, task_id: str, status: TaskStatus, **changes: datetime | str | None) -> Task:
        task = self._tasks.get(task_id)
        if task is None:
            raise TaskStateError(f"no task {task_id}")
        if status not in _NEXT.get(task.status, set()):
            raise TaskStateError(f"task {task_id} is {task.status}, so it cannot become {status}")
        moved = Task.model_validate({**task.model_dump(), "status": status, **changes})
        if not self._tasks.update(moved, expected=task.status):
            raise TaskStateError(f"task {task_id} was changed by someone else")
        return moved
