"""How the home page words times."""

from __future__ import annotations

from datetime import date, datetime


def clock(at: datetime) -> str:
    local = at.astimezone()
    return f"{(local.hour - 1) % 12 + 1}:{local:%M} {'AM' if local.hour < 12 else 'PM'}"


def moment(at: datetime, now: datetime) -> str:
    """For what has happened."""
    local = at.astimezone(now.tzinfo)
    age = (now.date() - local.date()).days
    if age <= 0:
        return clock(at)
    if age == 1:
        return "Yesterday"
    return f"{local:%A}" if age < 7 else f"{local:%b} {local.day}"


def day_name(day: date, today: date) -> str:
    """For what is still to come."""
    ahead = (day - today).days
    if ahead in (0, 1):
        return "Tomorrow" if ahead else "Today"
    return f"{day:%A, %B} {day.day}"
