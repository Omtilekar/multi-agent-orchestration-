"""Record of one tool call for the audit log."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NonNegativeFloat


class ToolCallStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"


class ToolCallRecord(BaseModel):
    """`args` can hold personal data, so this goes to the database only, never to a log line."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    run_id: str | None
    agent: str
    tool: str
    status: ToolCallStatus
    duration_s: NonNegativeFloat
    args: str
    """JSON, cut to a fixed length, so it may not parse."""
    result_sha256: str | None = None
    """Hash of the result. The result itself can be an email body, so it is never stored."""
    error_type: str | None = None
    finished_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
