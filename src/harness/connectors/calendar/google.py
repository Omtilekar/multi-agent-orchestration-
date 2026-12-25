"""The only place that talks to Google Calendar. It can list events, look at one, and add one. There is no
request that changes or deletes an event."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request

from harness.connectors.gmail.google import (
    REVOKE_URL,
    TOKEN_URL,
    GmailAnswerUnreadableError,
    GmailBusyError,
    GmailRefusedError,
    GmailSignInNeededError,
    GmailUnreachableError,
    NotFoundError,
    Send,
    transmit,
)
from harness.connectors.gmail.inbox import InboxError

EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
"""Of the main calendar of the account."""
_ADD_URL = f"{EVENTS_URL}?sendUpdates=none"
_READ_URL = re.compile(rf"{re.escape(EVENTS_URL)}(?:/[0-9a-v]+)?\?[^#\s]*")


class CalendarError(Exception):
    """The calendar could not be read, or an event not be added. The message holds nothing of an event."""


class CalendarUnreachableError(CalendarError):
    def __init__(self) -> None:
        super().__init__("Cannot reach Google. Check your internet connection")


class CalendarBusyError(CalendarError):
    def __init__(self) -> None:
        super().__init__(
            "Google Calendar is busy or has seen too many requests. Try again in a minute"
        )


class CalendarSignInNeededError(CalendarError):
    def __init__(self) -> None:
        super().__init__(
            "Not signed in to Google Calendar, or the sign-in has ended."
            " Run: uv run harness --login calendar"
        )


class CalendarRefusedError(CalendarError):
    """`reason` is a code from Google, or our own words."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            f"Google refused the request ({reason})."
            " See docs/calendar-setup.md, 'If it does not work'"
        )


class CalendarAnswerUnreadableError(CalendarError):
    def __init__(self) -> None:
        super().__init__("Google sent an answer that the harness does not understand")


class EventNotFoundError(CalendarError):
    pass


def send(request: Request) -> bytes:
    """Send one request and return the body."""
    method, url = request.get_method(), request.full_url
    allowed = (
        (method == "GET" and _READ_URL.fullmatch(url))
        or (method == "POST" and url == _ADD_URL)
        or (method == "POST" and url in (TOKEN_URL, REVOKE_URL))
    )
    if not allowed:
        raise ValueError("not a request the Calendar connector may send")
    return transmit(request)


def get_events(send: Send, token: str, params: Mapping[str, Any], event_id: str = "") -> bytes:
    url = f"{EVENTS_URL}{f'/{event_id}' if event_id else ''}?{urlencode(params, doseq=True)}"
    return send(Request(url, headers=_headers(token), method="GET"))  # noqa: S310


def add_event(send: Send, token: str, event: str) -> None:
    """`event` is JSON. No guests are ever told about it."""
    headers = {**_headers(token), "Content-Type": "application/json"}
    send(Request(_ADD_URL, data=event.encode(), headers=headers, method="POST"))  # noqa: S310


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@contextmanager
def calendar_errors() -> Iterator[None]:
    """The sign-in and the transport are shared with Gmail, but their errors speak of Gmail."""
    failure: CalendarError
    try:
        yield
        return
    except GmailUnreachableError:
        failure = CalendarUnreachableError()
    except GmailBusyError:
        failure = CalendarBusyError()
    except GmailSignInNeededError:
        failure = CalendarSignInNeededError()
    except GmailRefusedError as error:
        failure = CalendarRefusedError(error.reason)
    except GmailAnswerUnreadableError:
        failure = CalendarAnswerUnreadableError()
    except NotFoundError:
        failure = EventNotFoundError("The event is no longer there")
    except InboxError as error:  # signing in, or Credential Manager: already in plain words
        failure = CalendarError(str(error))
    raise failure
