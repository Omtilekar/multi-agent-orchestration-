"""A made-up calendar, read from a JSON file. Used by tests and by `harness --home --fake`."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, NonNegativeInt, PositiveInt, TypeAdapter

from harness.schemas import Agenda, CalendarEvent, NewEvent


class _FakeEvent(BaseModel):
    """Dated by days from today, so the calendar always looks fresh."""

    model_config = ConfigDict(extra="forbid")

    id: str
    in_days: NonNegativeInt
    at: time | None = None
    """None for the whole day."""
    minutes: PositiveInt = 60
    title: str
    place: str = ""


_FILE = TypeAdapter(list[_FakeEvent])


class FakeCalendar:
    """Keeps what is added until it is closed."""

    def __init__(self, path: Path, now: datetime) -> None:
        self._events = [_dated(fake, now) for fake in _FILE.validate_json(path.read_bytes())]

    def read(self, since: datetime, until: datetime) -> Agenda:
        found = [e for e in self._events if e.ends_at > since and e.starts_at < until]
        return Agenda(events=sorted(found, key=lambda event: event.starts_at), until=until)

    def add(self, event: NewEvent) -> bool:
        event_id = f"{event.key}0"
        if any(known.id == event_id for known in self._events):
            return False
        self._events.append(
            CalendarEvent(
                id=event_id, title=event.title, starts_at=event.starts_at, ends_at=event.ends_at
            )
        )
        return True


def _dated(fake: _FakeEvent, now: datetime) -> CalendarEvent:
    day = now.date() + timedelta(days=fake.in_days)
    # Without a time zone until the end, so that a change to or from summer time counts.
    start = datetime.combine(day, fake.at or time())
    end = start + (timedelta(minutes=fake.minutes) if fake.at else timedelta(days=1))
    return CalendarEvent(
        id=fake.id,
        title=fake.title,
        starts_at=start.astimezone(),
        ends_at=end.astimezone(),
        all_day=fake.at is None,
        place=fake.place,
    )
