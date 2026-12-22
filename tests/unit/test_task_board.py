"""Task board: allowed moves, claiming, and surviving a restart."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from harness.core.task_board import TaskBoard, TaskStateError
from harness.schemas import TaskStatus
from harness.storage import Database, TaskRepository


def open_board(tmp_path: Path) -> TaskBoard:
    return TaskBoard(TaskRepository(Database(tmp_path / "harness.db")))


@pytest.fixture
def board(tmp_path: Path) -> TaskBoard:
    return open_board(tmp_path)


def test_tasks_and_their_progress_survive_a_restart(board: TaskBoard, tmp_path: Path) -> None:
    email = board.add("run-1", "email", "Summarise unread mail")
    slack = board.add("run-1", "slack", "Summarise mentions")
    board.add("run-2", "email", "Something else")
    board.start(email.id)
    ended = board.finish(email.id, TaskStatus.PARTIAL, "TimeoutError")

    assert open_board(tmp_path).for_run("run-1") == [ended, slack]
    assert (ended.status, ended.error_type) == (TaskStatus.PARTIAL, "TimeoutError")
    assert ended.started_at and ended.finished_at
    assert ended.created_at <= ended.started_at <= ended.finished_at


def test_a_task_cannot_skip_a_step_or_end_twice(board: TaskBoard) -> None:
    task = board.add("run-1", "email", "goal")
    with pytest.raises(TaskStateError):
        board.finish(task.id, TaskStatus.DONE)
    board.start(task.id)
    with pytest.raises(ValueError):
        board.finish(task.id, TaskStatus.QUEUED)
    done = board.finish(task.id, TaskStatus.DONE)
    with pytest.raises(TaskStateError):
        board.finish(task.id, TaskStatus.FAILED)
    with pytest.raises(TaskStateError):
        board.start(task.id)
    assert board.for_run("run-1") == [done]


def test_an_error_message_is_refused(board: TaskBoard) -> None:
    task = board.add("run-1", "email", "goal")
    board.start(task.id)
    with pytest.raises(ValueError) as refused:
        board.finish(task.id, TaskStatus.FAILED, "could not read: message-fixture")
    assert "message-fixture" not in str(refused.value)
    assert board.for_run("run-1")[0].status == TaskStatus.RUNNING


def test_a_queued_task_can_be_cancelled(board: TaskBoard) -> None:
    task = board.add("run-1", "email", "goal")
    assert board.finish(task.id, TaskStatus.CANCELLED).started_at is None


def test_unknown_task(board: TaskBoard) -> None:
    with pytest.raises(TaskStateError):
        board.start("missing")


def test_only_one_of_several_claims_wins(board: TaskBoard) -> None:
    task = board.add("run-1", "email", "goal")

    def claim(_: int) -> bool:
        try:
            board.start(task.id)
        except TaskStateError:
            return False
        return True

    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(claim, range(8))) == 1
