"""What the harness needs from a calendar. Both the real and the made-up one have it."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from harness.schemas import Agenda, NewEvent


class Calendar(Protocol):
    """No method changes or deletes an event. Never give `add` to an agent: only the user may add."""

    def read(self, since: datetime, until: datetime) -> Agenda:
        """Events that touch this time span, in the order of time. Raises `CalendarError`."""
        ...

    def add(self, event: NewEvent) -> bool:
        """False if it was there already, whatever has been changed in it. Raises `CalendarError`."""
        ...
