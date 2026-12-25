"""The record of what went to the AI of another company."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NonNegativeInt


class SendStatus(StrEnum):
    STARTED = "started"
    """Not known yet how it ended. If that stays, the app stopped in between, and the text may be outside."""
    ANSWERED = "answered"
    FAILED = "failed"
    """No answer that could be used. The text may still have arrived."""


class OutsideSend(BaseModel):
    """One public article that left this PC."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    ai: str
    """Company and model."""
    title: str
    """The headline, which is public."""
    characters: NonNegativeInt
    status: SendStatus = SendStatus.STARTED
    sent_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
