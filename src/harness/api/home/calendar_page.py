"""The calendar on the home page: its card, its page, and the form that adds a meeting from a mail."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta

from harness.agents.meetings import meeting_key, meeting_title
from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.desk import CALENDAR_DAYS, Desk
from harness.api.home.parts import clock, day_name
from harness.schemas import MAX_TITLE_CHARS, CalendarEvent, Email, FoundMeetings, ProposedTime

REMINDER_NOTE = "Google reminds you 10 minutes before."


def events_by_day(events: Sequence[CalendarEvent], today: date) -> dict[date, list[CalendarEvent]]:
    """One that has begun on an earlier day counts as today."""
    days: dict[date, list[CalendarEvent]] = {}
    for event in events:
        days.setdefault(max(event.starts_at.astimezone().date(), today), []).append(event)
    return dict(sorted(days.items()))


def when(event: CalendarEvent, now: datetime) -> str:
    """Such as "Tomorrow, 9:30 AM"."""
    day = max(event.starts_at.astimezone().date(), now.date())
    return f"{day_name(day, now.date())}, {'all day' if event.all_day else clock(event.starts_at)}"


def hours(event: CalendarEvent) -> str:
    if event.all_day:
        last = (event.ends_at - timedelta(seconds=1)).astimezone().date()
        until = last > event.starts_at.astimezone().date()
        return f"All day, until {last:%B} {last.day}" if until else "All day"
    return span(event.starts_at, event.ends_at)


def span(starts_at: datetime, ends_at: datetime) -> str:
    start, end = starts_at.astimezone(), ends_at.astimezone()
    if start.date() == end.date():
        return f"{clock(start)} to {clock(end)}"
    return f"{clock(start)} to {clock(end)} on {end:%B} {end.day}"


def meeting_part(
    desk: Desk, email: Email, found: FoundMeetings, address: str, now: datetime
) -> list[Child]:
    """What the open mail shows about its meetings. A form for the first time, the others folded."""
    keys = {meeting_key(email, time): time for time in found.times}
    for key, time in keys.items():
        if desk.is_added(key):
            return [
                element("h2", "Meeting"),
                element("p", _added(desk, key, time, now), class_="note", role="status"),
            ]
    coming = {key: time for key, time in keys.items() if time.starts_at > now}
    if not coming:
        return []
    content: list[Child] = [element("h2", "Meeting in this mail")]
    if not found.checked:
        text = "The model could not check if this is a meeting, so look at the mail first."
        content.append(element("p", text, class_="quiet"))
    # The one that the user has just tried comes first.
    tried = [key for key in coming if desk.adding(key).typed]
    first = tried[-1] if tried else next(iter(coming))
    content.append(_form(desk, email, first, coming[first], address, now))
    for key, time in coming.items():
        if key != first:
            text = f"Or {_long(time.starts_at, now)}"
            form = _form(desk, email, key, time, address, now)
            content.append(element("details", element("summary", text), form))
    return content


def _added(desk: Desk, key: str, time: ProposedTime, now: datetime) -> str:
    """As it is in the calendar now: the user may have moved it."""
    events = desk.agenda.value.events if desk.agenda.value else []
    event = next((event for event in events if event.id.startswith(key)), None)
    if event:
        return f"In your calendar: {_long(event.starts_at, now)}. {REMINDER_NOTE}"
    return f"Added to your calendar. {REMINDER_NOTE}"


def _long(at: datetime, now: datetime) -> str:
    local = at.astimezone()
    return f"{day_name(local.date(), now.date())}, {clock(local)}"


def _form(
    desk: Desk, email: Email, key: str, time: ProposedTime, address: str, now: datetime
) -> Markup:
    adding = desk.adding(key)
    start, end = time.starts_at.astimezone(), time.ends_at.astimezone()
    values: Mapping[str, str] = adding.typed or {
        "title": meeting_title(email),
        "day": f"{start:%Y-%m-%d}",
        "starts": f"{start:%H:%M}",
        "ends": f"{end:%H:%M}" if end.date() == start.date() else "23:59",
    }
    if adding.slot.busy:
        return element("p", "Adding it to your calendar...", class_="working")
    clashes = [
        event.title or "an event without a title"
        for event in (desk.agenda.value.events if desk.agenda.value else [])
        if not event.all_day and event.starts_at < time.ends_at and event.ends_at > time.starts_at
    ]

    def field(name: str, label: str, kind: str) -> Markup:
        own_id = f"{name}-{key}"
        return element(
            "div",
            element("label", label, for_=own_id),
            element(
                "input",
                id=own_id,
                name=name,
                type=kind,
                value=values.get(name, ""),
                required="",
                maxlength=MAX_TITLE_CHARS if kind == "text" else None,
                autocomplete="off",
                spellcheck="false",
            ),
        )

    return element(
        "form",
        element("p", f'{_long(start, now)}. In the mail: "{time.quote}"'),
        element("p", time.doubt, class_="problem") if time.doubt else None,
        element("p", f"You already have then: {', '.join(clashes)}.", class_="problem")
        if clashes
        else None,
        element("input", type="hidden", name="key", value=key),
        field("title", "Title", "text"),
        element(
            "div",
            field("day", "Day", "date"),
            field("starts", "From", "time"),
            field("ends", "To", "time"),
            class_="when",
        ),
        element("p", adding.slot.problem, class_="problem") if adding.slot.problem else None,
        element(
            "div",
            element("button", "Add to Google Calendar", type="submit", class_="primary"),
            element("span", REMINDER_NOTE, class_="quiet"),
            class_="end",
        ),
        method="post",
        action=address,
        class_="meeting",
    )


def nothing_planned() -> str:
    return f"Nothing in the next {CALENDAR_DAYS} days."
