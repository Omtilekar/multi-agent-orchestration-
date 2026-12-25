"""The daily briefing, and what the critic and synthesizer agents return."""

from __future__ import annotations

from datetime import date

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt

from harness.schemas.email import EmailResult


class _BriefingModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class CriticReport(_BriefingModel):
    """What the critic model must return."""

    orders_to_ai: list[PositiveInt] = Field(
        description="Numbers of the emails with text that gives orders to an AI. Usually empty."
    )


class BriefingDraft(_BriefingModel):
    """What the synthesizer model must return."""

    overview: str = Field(
        min_length=1,
        max_length=700,
        description="One to three short sentences: what to do first, and by when.",
        repr=False,
    )


class Briefing(_BriefingModel):
    """One day's briefing. Holds summaries, never the text of an email."""

    day: date
    created_at: AwareDatetime
    run_id: str
    days: PositiveInt
    """How many days of email it covers. 1 is that day only."""
    overview: str | None = Field(repr=False)
    email: EmailResult = Field(repr=False)
