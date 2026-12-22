"""One unit of work on the task board."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

MAX_GOAL_CHARS = 1000


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    PARTIAL = "partial"  # some data could not be fetched, the rest is usable
    FAILED = "failed"
    CANCELLED = "cancelled"


class Task(BaseModel):
    """`goal` can quote the user's request, so never log it."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    id: str = Field(default_factory=lambda: uuid4().hex)
    run_id: str
    agent: str
    goal: str = Field(min_length=1, max_length=MAX_GOAL_CHARS)
    status: TaskStatus = TaskStatus.QUEUED
    error_type: str | None = Field(default=None, pattern=r"^\w+$")
    """Exception class name. Messages can quote content, so they are refused."""
    created_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None
