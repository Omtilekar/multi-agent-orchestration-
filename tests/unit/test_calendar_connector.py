"""Google Calendar, with a made-up Google. Signing in is tested with Gmail, which shares the flow."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest
from test_gmail_auth import Browser, FakeGoogle, MemoryStore, write_client

from harness.connectors.calendar import CalendarError, FakeCalendar, GoogleCalendar, log_in, log_out
from harness.connectors.calendar import google as calendar_google
from harness.connectors.calendar.auth import SCOPE
from harness.connectors.calendar.google import (
    EVENTS_URL,
    CalendarAnswerUnreadableError,
    CalendarBusyError,
    CalendarRefusedError,
    CalendarSignInNeededError,
    CalendarUnreachableError,
    send,
)
from harness.connectors.gmail.credentials import SignIn
from harness.connectors.gmail.google import (
    GmailBusyError,
    GmailRefusedError,
    GmailSignInNeededError,
    GmailUnreachableError,
    NotFoundError,
)
from harness.schemas import NewEvent

GMAIL = SignIn(client_id="id-1", client_secret="hush", refresh_token="refresh-mail")  # noqa: S106
SAVED = SignIn(client_id="id-1", client_secret="hush", refresh_token="refresh-1")  # noqa: S106
NOW = datetime(2027, 1, 6, 9).astimezone()
KEY = "abc123"
EVENT = NewEvent(key=KEY, title="Pilot review", starts_at=NOW, ends_at=NOW + timedelta(minutes=30))


class Google:
    """Keeps events by their ID."""

    def __init__(self, *items: dict[str, Any], **answer: Any) -> None:
        self.answer = {"items": list(items), **answer}
        self.events: dict[str, dict[str, Any]] = {}
        self.requests: list[Request] = []
        self.failure: Exception | None = None

    def __call__(self, request: Request) -> bytes:
        if request.full_url.startswith("https://oauth2"):
            return json.dumps({"access_token": "access-1", "expires_in": 3600}).encode()
        assert request.get_header("Authorization") == "Bearer access-1"
        self.requests.append(request)
        if self.failure:
            raise self.failure
        if request.data:
            assert isinstance(request.data, bytes)
            event = json.loads(request.data)
            if event["id"] in self.events:
                raise GmailRefusedError("duplicate")
            self.events[event["id"]] = {**event, "status": "confirmed"}
            return b"{}"
        if found := re.search(r"/events/(\w+)", request.full_url):
            if found[1] not in self.events:
                raise NotFoundError
            return json.dumps({"status": self.events[found[1]]["status"]}).encode()
        return json.dumps(self.answer).encode()


def calendar(google: Google) -> GoogleCalendar:
    return GoogleCalendar(MemoryStore(SAVED), google)


def event(**changes: Any) -> dict[str, Any]:
    start = {"dateTime": "2027-01-07T15:00:00-05:00"}
    return {
        "id": "1",
        "status": "confirmed",
        "summary": "Dentist",
        "start": start,
        "end": {"dateTime": "2027-01-07T15:45:00-05:00"},
        **changes,
    }


def test_events_are_read() -> None:
    whole_day = event(id="2", start={"date": "2027-01-08"}, end={"date": "2027-01-09"})
    google = Google(event(location="Mill Street"), whole_day, nextPageToken="more")
    found = calendar(google).read(NOW, NOW + timedelta(days=30))
    first, second = found.events
    assert (first.title, first.place, first.all_day) == ("Dentist", "Mill Street", False)
    assert first.ends_at - first.starts_at == timedelta(minutes=45)
    assert second.all_day and second.starts_at == datetime(2027, 1, 8).astimezone()
    assert found.more
    [request] = google.requests
    query = parse_qs(urlsplit(request.full_url).query)
    assert request.get_method() == "GET"
    assert query["timeMin"] == [NOW.isoformat()] and query["singleEvents"] == ["true"]


def test_declined_and_cancelled_events_are_left_out() -> None:
    declined = [{"self": True, "responseStatus": "declined"}]
    other = [{"responseStatus": "declined"}, {"self": True, "responseStatus": "accepted"}]
    google = Google(
        event(id="a", attendees=declined), event(id="b", status="cancelled"), event(attendees=other)
    )
    assert [e.id for e in calendar(google).read(NOW, NOW).events] == ["1"]


@pytest.mark.parametrize("item", [{"id": "1"}, {"id": "1", "start": {}, "end": {}}])
def test_an_odd_answer_is_not_quoted(item: dict[str, Any]) -> None:
    google = Google({"summary": "Secret", **item})
    with pytest.raises(CalendarAnswerUnreadableError) as caught:
        calendar(google).read(NOW, NOW)
    assert "Secret" not in str(caught.value) and caught.value.__cause__ is None


def test_an_event_is_added_with_a_reminder_10_minutes_before() -> None:
    google = Google()
    assert calendar(google).add(EVENT)
    [added] = google.events.values()
    for end in ("start", "end"):
        added[end] = datetime.fromisoformat(added[end]["dateTime"])
    assert added == {
        "id": f"{KEY}0",
        "summary": "Pilot review",
        "start": NOW,
        "end": NOW + timedelta(minutes=30),
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]},
        "status": "confirmed",
    }
    assert google.requests[0].full_url == f"{EVENTS_URL}?sendUpdates=none"


def test_the_same_event_is_added_once_but_again_if_the_user_deleted_it() -> None:
    google = Google()
    assert calendar(google).add(EVENT)
    assert not calendar(google).add(EVENT)
    assert list(google.events) == [f"{KEY}0"]
    google.events[f"{KEY}0"]["status"] = "cancelled"
    assert calendar(google).add(EVENT)
    assert not calendar(google).add(EVENT)
    assert list(google.events) == [f"{KEY}0", f"{KEY}1"]


@pytest.mark.parametrize(
    ("failure", "expected", "words"),
    [
        (GmailBusyError(), CalendarBusyError, "Calendar is busy"),
        (GmailUnreachableError(), CalendarUnreachableError, "internet"),
        (GmailSignInNeededError(), CalendarSignInNeededError, "--login calendar"),
        (GmailRefusedError("accessNotConfigured"), CalendarRefusedError, "calendar-setup.md"),
    ],
)
def test_errors_speak_of_the_calendar(
    failure: Exception, expected: type[CalendarError], words: str
) -> None:
    google = Google()
    google.failure = failure
    for work in (lambda c: c.read(NOW, NOW), lambda c: c.add(EVENT)):
        with pytest.raises(expected, match=words) as caught:
            work(calendar(google))
        assert "Gmail" not in str(caught.value)


def test_without_a_sign_in_the_user_is_told_how() -> None:
    with pytest.raises(CalendarSignInNeededError, match="--login calendar"):
        GoogleCalendar(MemoryStore(), Google()).read(NOW, NOW)


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("DELETE", f"{EVENTS_URL}/abc?"),
        ("PATCH", f"{EVENTS_URL}/abc?"),
        ("PUT", f"{EVENTS_URL}/abc?"),
        ("POST", f"{EVENTS_URL}/abc/move?destination=x"),
        ("POST", f"{EVENTS_URL}?sendUpdates=all"),
        ("POST", f"{EVENTS_URL}/quickAdd?text=x"),
        ("GET", f"{EVENTS_URL}/../../x/events?"),
        ("GET", "https://www.googleapis.com/calendar/v3/users/me/calendarList?"),
        ("GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages?"),
        ("GET", f"{EVENTS_URL}.evil.example/?"),
    ],
)
def test_nothing_else_can_be_sent(method: str, url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar_google, "transmit", lambda request: pytest.fail("it was sent"))
    with pytest.raises(ValueError, match="may send"):
        send(Request(url, method=method))  # noqa: S310


def test_login_uses_the_client_of_gmail_and_its_own_permission(tmp_path: Path) -> None:
    store, google, browser = MemoryStore(), FakeGoogle(scope=SCOPE), Browser(code="code-1")
    log_in(tmp_path, store, [MemoryStore(GMAIL)], browser, google)
    assert store.saved == SAVED
    assert browser.asked["scope"] == "https://www.googleapis.com/auth/calendar.events.owned"


def test_login_works_without_gmail(tmp_path: Path) -> None:
    write_client(tmp_path, "installed")
    store = MemoryStore()
    log_in(tmp_path, store, [MemoryStore()], Browser(code="code-1"), FakeGoogle(scope=SCOPE))
    assert store.saved == SAVED


@pytest.mark.parametrize("scope", ["", f"{SCOPE} https://www.googleapis.com/auth/calendar"])
def test_any_other_permission_is_not_saved(tmp_path: Path, scope: str) -> None:
    store, google = MemoryStore(), FakeGoogle(scope=scope)
    with pytest.raises(CalendarError, match="did not grant"):
        log_in(tmp_path, store, [MemoryStore(GMAIL)], Browser(code="code-1"), google)
    assert store.saved is None
    assert len(google.forms) == 1, "ending it at Google would end Gmail too"


def test_logout_does_not_sign_out_of_gmail() -> None:
    store, google = MemoryStore(SAVED), FakeGoogle()
    assert not log_out(store, [MemoryStore(GMAIL)], google)
    assert store.saved is None and google.forms == []
    store.saved = SAVED
    assert log_out(store, [MemoryStore()], google)
    assert store.saved is None and google.forms == [{"token": "refresh-1"}]


def test_the_made_up_calendar_keeps_what_is_added(fixtures_dir: Path) -> None:
    made_up = FakeCalendar(fixtures_dir / "calendar" / "events.json", NOW)
    before = made_up.read(NOW, NOW + timedelta(days=30)).events
    assert any(e.all_day for e in before) and before == sorted(before, key=lambda e: e.starts_at)
    assert made_up.add(EVENT) and not made_up.add(EVENT)
    assert len(made_up.read(NOW, NOW + timedelta(days=30)).events) == len(before) + 1
