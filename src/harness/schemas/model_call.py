"""Metadata-only record of one model call."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
)


class ModelCallStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"
    ABANDONED = "abandoned"  # the caller stopped reading the stream early


class ModelCallRecord(BaseModel):
    """What the audit log keeps about a call. Never add prompt or response text here."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str | None
    model: str
    status: ModelCallStatus
    queue_wait_s: NonNegativeFloat
    duration_s: NonNegativeFloat
    prompt_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    error_type: str | None = None
    """Exception class name or model error code. Messages can quote content, so they are left out."""
    finished_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
