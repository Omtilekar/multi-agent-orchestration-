"""The main Google calendar of the user."""

from __future__ import annotations

import datetime as dt

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.calendar.google import (
    CalendarAnswerUnreadableError,
    CalendarRefusedError,
    EventNotFoundError,
    add_event,
    calendar_errors,
    get_events,
    send,
)
from harness.connectors.gmail.auth import AccessToken
from harness.connectors.gmail.credentials import SignInStore
from harness.connectors.gmail.google import Send
from harness.schemas import Agenda, CalendarEvent, NewEvent

MAX_EVENTS = 250
_MAX_COPIES = 5
"""An event that the user deleted keeps its ID at Google, so a new one needs another."""
_KINDS = ["default", "focusTime", "fromGmail", "outOfOffice"]  # no birthdays and work places
_FIELDS = (
    "nextPageToken,items(id,status,summary,location,htmlLink,start(date,dateTime),"
    "end(date,dateTime),attendees(self,responseStatus))"
)


class _GoogleModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)


class _Time(_GoogleModel):
    date: dt.date | None = None
    dateTime: AwareDatetime | None = None  # noqa: N815  (Google's names)

    def moment(self) -> dt.datetime:
        if self.dateTime:
            return self.dateTime
        if self.date is None:
            raise CalendarAnswerUnreadableError
        return dt.datetime(self.date.year, self.date.month, self.date.day).astimezone()


class _Guest(_GoogleModel):
    is_user: bool = Field(default=False, alias="self")
    responseStatus: str = ""  # noqa: N815


class _Event(_GoogleModel):
    id: str
    status: str = ""
    summary: str = Field(default="", repr=False)
    location: str = Field(default="", repr=False)
    htmlLink: str = Field(default="", repr=False)  # noqa: N815
    start: _Time
    end: _Time
    attendees: list[_Guest] = []

    @property
    def counts(self) -> bool:
        declined = any(g.is_user and g.responseStatus == "declined" for g in self.attendees)
        return self.status != "cancelled" and not declined

    def to_event(self) -> CalendarEvent:
        return CalendarEvent(
            id=self.id,
            title=self.summary,
            starts_at=self.start.moment(),
            ends_at=self.end.moment(),
            all_day=self.start.dateTime is None,
            place=self.location,
            url=self.htmlLink,
        )


class _Page(_GoogleModel):
    items: list[_Event] = []
    nextPageToken: str | None = None  # noqa: N815


class _Status(_GoogleModel):
    status: str


class GoogleCalendar:
    """Safe to share by threads."""

    def __init__(
        self, store: SignInStore, send: Send = send, token: AccessToken | None = None
    ) -> None:
        """Whoever changes the account needs `token`, to make it forget the one from before."""
        self._send = send
        self._token = token or AccessToken(store, send)

    def read(self, since: dt.datetime, until: dt.datetime) -> Agenda:
        params = {
            "singleEvents": "true",  # each date of a repeated event
            "orderBy": "startTime",
            "timeMin": since.isoformat(timespec="seconds"),
            "timeMax": until.isoformat(timespec="seconds"),
            "maxResults": MAX_EVENTS,
            "eventTypes": _KINDS,
            "fields": _FIELDS,
        }
        with calendar_errors():
            answer = get_events(self._send, self._token.get(), params)
        try:
            page = _Page.model_validate_json(answer)
            events = [event.to_event() for event in page.items if event.counts]
        except (ValidationError, OverflowError):
            raise CalendarAnswerUnreadableError from None
        return Agenda(events=events, until=until, more=page.nextPageToken is not None)

    def add(self, event: NewEvent) -> bool:
        for copy in range(_MAX_COPIES):
            event_id = f"{event.key}{copy}"
            try:
                with calendar_errors():
                    add_event(self._send, self._token.get(), _to_json(event, event_id))
                return True
            except CalendarRefusedError as error:
                if error.reason != "duplicate":
                    raise
            if not self._was_deleted(event_id):
                return False
        raise CalendarRefusedError("duplicate")

    def _was_deleted(self, event_id: str) -> bool:
        try:
            with calendar_errors():
                answer = get_events(self._send, self._token.get(), {"fields": "status"}, event_id)
        except EventNotFoundError:
            return True
        try:
            return _Status.model_validate_json(answer).status == "cancelled"
        except ValidationError:
            raise CalendarAnswerUnreadableError from None


class _NewTime(_GoogleModel):
    dateTime: AwareDatetime  # noqa: N815


class _Reminder(_GoogleModel):
    method: str = "popup"
    minutes: int


class _Reminders(_GoogleModel):
    useDefault: bool = False  # noqa: N815
    overrides: list[_Reminder]


class _NewEvent(_GoogleModel):
    id: str
    summary: str = Field(repr=False)
    start: _NewTime
    end: _NewTime
    reminders: _Reminders


def _to_json(event: NewEvent, event_id: str) -> str:
    """Only what the user has seen in the form: nothing else of the email goes to the calendar."""
    return _NewEvent(
        id=event_id,
        summary=event.title,
        start=_NewTime(dateTime=event.starts_at),
        end=_NewTime(dateTime=event.ends_at),
        reminders=_Reminders(overrides=[_Reminder(minutes=event.remind_minutes)]),
    ).model_dump_json()
