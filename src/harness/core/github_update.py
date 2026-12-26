"""Collects one GitHub update and records it on the task board and in the audit log."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from uuid import uuid4

from harness.connectors.github import GitHub, GitHubError
from harness.connectors.github.api import GitHubBusyError, GitHubUnreachableError
from harness.core.audit import audited_call
from harness.core.errors import ToolError
from harness.core.task_board import TaskBoard
from harness.core.tracing import step
from harness.llm import run_context
from harness.schemas import GitHubUpdate, StepKind, StepStatus, TaskStatus
from harness.storage import AuditRepository, Database, TaskRepository

AGENT = "github"
DAILY_GOAL = "Daily GitHub update"
GOAL = "GitHub update"
MIN_AGE = timedelta(days=1)
MAX_AGE = timedelta(days=7)

# A PC that just woke up may need a while to get online.
WAITS_S = (20, 60, 180)


def collect_updates(
    github: GitHub,
    database: Database,
    now: datetime,
    *,
    daily: bool,
    waits_s: Sequence[float] = WAITS_S,
    sleep: Callable[[float], None] = time.sleep,
) -> GitHubUpdate:
    """A daily update tries again while the PC is offline. Raises `GitHubError`."""
    tasks = TaskRepository(database)
    last = tasks.last_finished(AGENT, DAILY_GOAL)
    since = start_of_update(now, last.created_at if last else None)
    board, run_id = TaskBoard(tasks), uuid4().hex
    task = board.add(run_id, AGENT, DAILY_GOAL if daily else GOAL)
    board.start(task.id)
    problem: GitHubError | None = None

    async def read_github(since: datetime) -> GitHubUpdate:
        nonlocal problem
        try:
            return await asyncio.to_thread(github.read_updates, since, now)
        except GitHubError as error:  # else only its class name would be left
            problem = error
            raise

    audit = AuditRepository(database)
    waits = list(waits_s) if daily else []
    try:
        with run_context(run_id), step(audit, run_id, StepKind.AGENT, AGENT) as trace:
            while True:
                problem = None
                try:
                    update = asyncio.run(audited_call(audit, AGENT, read_github, {"since": since}))
                    trace.end(StepStatus.PARTIAL if update.problems else StepStatus.OK)
                    break
                except ToolError:
                    if not (waits and isinstance(problem, GitHubUnreachableError)):
                        raise
                    sleep(waits.pop(0))
    except ToolError as error:
        board.finish(task.id, TaskStatus.FAILED, error.error_type)
        if problem is None:
            raise
    except BaseException as error:
        board.finish(task.id, TaskStatus.CANCELLED, type(error).__name__)
        raise
    else:
        # The error type keeps `last_finished` from counting it, so the next update covers the same time.
        missed = GitHubBusyError.__name__ if update.try_again else None
        status = TaskStatus.PARTIAL if update.problems else TaskStatus.DONE
        board.finish(task.id, status, missed)
        return update
    raise problem


def start_of_update(now: datetime, last_daily: datetime | None) -> datetime:
    """From the last daily update on, so that nothing is missed when the PC was off. At least a day and at
    most a week."""
    since = min(last_daily or now, now - MIN_AGE)
    return max(since, now - MAX_AGE).astimezone(now.tzinfo)
