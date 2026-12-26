"""One step of a run, for its trace. Holds names, times and token counts, and never any text of a user, an email or a model."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    model_validator,
)


class StepKind(StrEnum):
    AGENT = "agent"
    """An agent works on its task."""
    TURN = "turn"
    """An agent is asked once. It has more than one turn if its draft goes back, or if its work has several parts."""
    MODEL = "model"
    EMBEDDING = "embedding"
    TOOL = "tool"


class StepStatus(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    ERROR = "error"
    CANCELLED = "cancelled"
    ABANDONED = "abandoned"  # the caller stopped reading the answer of the model early


class StepFacts(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    kind: StepKind
    name: str = Field(min_length=1, max_length=100)
    """Of the agent, tool or model, or the number of the turn. Always one of our own names."""
    agent: str | None = Field(default=None, max_length=100)
    status: StepStatus = StepStatus.OK
    error_type: str | None = Field(default=None, pattern=r"^\w+$")
    """Exception class name. Messages can quote content, so they are refused."""
    waited_s: NonNegativeFloat | None = None
    """Until the model began: the wait for the graphics card, and getting ready."""
    prompt_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None


class SpanRecord(StepFacts):
    """A finished step, as OpenTelemetry sees it."""

    run_id: str
    span_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    parent_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    """None if it belongs to the run itself."""
    started_at: AwareDatetime
    ended_at: AwareDatetime

    @model_validator(mode="after")
    def _ends_after_its_start(self) -> Self:
        if self.ended_at < self.started_at:  # the clock of the PC was set back
            raise ValueError("a step cannot end before it starts")
        return self

    @property
    def seconds(self) -> float:
        return (self.ended_at - self.started_at).total_seconds()
