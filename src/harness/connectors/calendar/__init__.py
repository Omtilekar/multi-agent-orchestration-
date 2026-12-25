"""Calendar connector: reads events, and adds one that the user has confirmed."""

from __future__ import annotations

from harness.connectors.calendar.auth import calendar_store, calendar_token, log_in, log_out
from harness.connectors.calendar.calendar import Calendar
from harness.connectors.calendar.fake import FakeCalendar
from harness.connectors.calendar.google import CalendarError
from harness.connectors.calendar.real import GoogleCalendar

__all__ = [
    "Calendar",
    "CalendarError",
    "FakeCalendar",
    "GoogleCalendar",
    "calendar_store",
    "calendar_token",
    "log_in",
    "log_out",
]
