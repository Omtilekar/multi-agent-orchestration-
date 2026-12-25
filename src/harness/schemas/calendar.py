"""Events of the user's calendar, and meetings that somebody proposes in an email."""

from __future__ import annotations

from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt, model_validator

MAX_TITLE_CHARS = 200


class _CalendarModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class CalendarEvent(_CalendarModel):
    """Title and place can come from whoever sent the invitation, so they are untrusted."""

    id: str
    title: str = Field(repr=False)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    all_day: bool = False
    """From midnight to midnight, in the time zone of this PC."""
    place: str = Field(default="", repr=False)
    url: str = Field(default="", repr=False)


class Agenda(_CalendarModel):
    """What is in the calendar for one time span, in the order of time."""

    events: list[CalendarEvent]
    until: AwareDatetime
    more: bool = False
    """There are later events in this span that were not read."""


class NewEvent(_CalendarModel):
    """What the user has checked and wants in the calendar."""

    key: str = Field(pattern=r"^[0-9a-v]{5,64}$")
    """The same for the same meeting, so that it is not added twice."""
    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS, repr=False)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    remind_minutes: PositiveInt = 10

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> Self:
        if self.ends_at <= self.starts_at:
            raise ValueError("the end must come after the start")
        return self


class ProposedTime(_CalendarModel):
    """A day with a time of day that an email names. Worked out by code."""

    quote: str = Field(repr=False)
    """The words of the email."""
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    doubt: str | None = None
    """Why the user should check it, in our own words."""


class MeetingReport(_CalendarModel):
    """What the model must return for the times in one email."""

    meetings: list[PositiveInt] = Field(
        description="The numbers of the times at which the sender wants to meet or talk to the user. "
        "Empty if there are none."
    )


class FoundMeetings(_CalendarModel):
    """The times at which somebody wants to meet the user, from one email."""

    times: list[ProposedTime]
    checked: bool = True
    """False if the model could not say which of the times are meetings, so that all are listed."""
