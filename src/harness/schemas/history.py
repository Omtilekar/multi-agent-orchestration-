"""What the critic flagged, and the views of past runs that the dashboard shows."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NonNegativeFloat, NonNegativeInt

from harness.schemas.email import EmailSource
from harness.schemas.task import TaskStatus


class _HistoryModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class CriticFlagKind(StrEnum):
    WITHHELD = "withheld"
    """An email with a known order to an AI. No model saw its text."""
    DOUBTFUL = "doubtful"
    """An email in which the critic agent saw an order to an AI, after the email agent had read it."""
    MISTAKE = "mistake"
    """Something wrong in a draft."""
    WARNING = "warning"
    """The answer was given, but a check or a part of it is missing."""
    BLOCKED = "blocked"
    """Something that an agent may not do was stopped by code: a tool call, too much work, or a link in an answer."""


class CriticFlag(_HistoryModel):
    run_id: str
    kind: CriticFlagKind
    detail: str
    """In our own words. Never put email text here."""
    email_id: str | None = None
    created_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class FlagEntry(_HistoryModel):
    flag: CriticFlag
    email: EmailSource | None = Field(default=None, repr=False)
    """Known only if the run saved a briefing."""


class RunStatus(StrEnum):
    RUNNING = "running"
    UNFINISHED = "unfinished"  # nothing happened for a long time, so it probably crashed
    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RunSummary(_HistoryModel):
    run_id: str
    goal: str | None = Field(repr=False)
    """Of its first task. A run without tasks, such as one that only listed news, has none."""
    agents: list[str]
    status: RunStatus
    started_at: AwareDatetime
    ended_at: AwareDatetime
    """When something last happened in it."""
    tool_calls: NonNegativeInt
    model_calls: NonNegativeInt
    flags: NonNegativeInt


class CallKind(StrEnum):
    TOOL = "tool"
    MODEL = "model"


class CallEntry(_HistoryModel):
    """One row of the audit log: a tool call or a model call."""

    kind: CallKind
    run_id: str | None
    agent: str | None
    """Not recorded for model calls."""
    name: str
    status: str
    duration_s: NonNegativeFloat
    queue_wait_s: NonNegativeFloat | None
    prompt_tokens: NonNegativeInt | None
    output_tokens: NonNegativeInt | None
    args: str | None = Field(repr=False)
    result_sha256: str | None
    error_type: str | None
    finished_at: AwareDatetime


class AgentActivity(_HistoryModel):
    """What one agent did in a period."""

    agent: str
    status: RunStatus | TaskStatus
    """Of the task that it works on, or else of its last one."""
    run_id: str
    goal: str = Field(repr=False)
    active_at: AwareDatetime
    tasks: NonNegativeInt
    failed: NonNegativeInt
    """Failed or unfinished."""
    average_s: NonNegativeFloat | None
    """None if no task was completed."""


class DayCount(_HistoryModel):
    day: date
    runs: NonNegativeInt
    failed: NonNegativeInt
    """Failed or unfinished."""


class HistoryTotals(_HistoryModel):
    """Counts only, so it holds nothing personal."""

    runs: NonNegativeInt
    tool_calls: NonNegativeInt
    model_calls: NonNegativeInt
    withheld: NonNegativeInt
    """Emails that no model saw. One that is found in several runs counts once."""
    days: list[DayCount]


class HistoryPage[Entry: BaseModel](_HistoryModel):
    entries: list[Entry]
    total: NonNegativeInt
    number: int
    """This page, from 1."""
    pages: int
