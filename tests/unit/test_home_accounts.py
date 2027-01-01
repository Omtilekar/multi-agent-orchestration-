"""Connecting accounts from the Profile page, with made-up stores and sign-ins."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from threading import Event
from urllib.parse import parse_qs, urlsplit

import pytest

from harness.api.home import accounts as accounts_module
from harness.api.home.accounts import (
    SLACK_CLIENT,
    Account,
    Extra,
    Place,
    SavedButFailedError,
    real_accounts,
)
from harness.connectors.calendar.google import CalendarRefusedError
from harness.connectors.gmail import AccessToken
from harness.connectors.gmail.auth import SignInError
from harness.connectors.gmail.credentials import SignIn
from harness.connectors.slack import SlackError
from harness.connectors.slack.auth import MANIFEST, NEW_APP_URL, SlackSignIn
from harness.schemas import Card
from harness.storage import Database, SettingsRepository
from harness.storage.database import PROJECT_ROOT


class Store[T]:
    def __init__(self) -> None:
        self.saved: T | None = None

    def load(self) -> T | None:
        return self.saved

    def save(self, value: T) -> None:
        self.saved = value

    def delete(self) -> None:
        self.saved = None


CLIENT = json.dumps({"installed": {"client_id": "id-1", "client_secret": "hush"}})
SAVED = SignIn(client_id="id-2", client_secret="hush", refresh_token="refresh")  # noqa: S106


@pytest.fixture
def gmail() -> Store[SignIn]:
    return Store()


@pytest.fixture
def calendar() -> Store[SignIn]:
    return Store()


@pytest.fixture
def sending() -> Store[SignIn]:
    return Store()


@pytest.fixture
def slack() -> Store[SlackSignIn]:
    return Store()


@pytest.fixture
def settings(tmp_path: Path) -> SettingsRepository:
    return SettingsRepository(Database(tmp_path / "test.db"))


@pytest.fixture
def accounts(
    tmp_path: Path,
    gmail: Store[SignIn],
    calendar: Store[SignIn],
    sending: Store[SignIn],
    slack: Store[SlackSignIn],
    settings: SettingsRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[Place, Account]:
    monkeypatch.delenv("HARNESS_SLACK_CLIENT_ID", raising=False)
    return real_accounts(
        gmail=gmail,
        token=AccessToken(gmail),
        calendar=calendar,
        calendar_token=AccessToken(calendar),
        sending=sending,
        sending_token=AccessToken(sending),
        secrets=tmp_path,
        slack=slack,
        github=Store[str](),
        settings=settings,
    )


def nothing(url: str) -> None:
    pass


def test_gmail_uses_the_chosen_file_or_the_client_from_before(
    accounts: dict[Place, Account], gmail: Store[SignIn], monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[str] = []

    def log_in(
        folder: Path,
        store: object,
        browser: Callable[[str], object],
        *,
        client: SignIn,
        cancelled: Event,
        shared: bool,
    ) -> str:
        used.append(client.client_id)
        return "om@home.example"

    monkeypatch.setattr(accounts_module, "log_in_to_gmail", log_in)
    account = accounts[Card.MAILS]
    assert account.needs_setup() and not account.is_connected()
    assert account.connect({"value": CLIENT}, nothing, Event()) == "om@home.example"
    gmail.save(SAVED)
    assert account.is_connected() and not account.needs_setup()
    account.connect({}, nothing, Event())
    assert used == ["id-1", "id-2"]
    with pytest.raises(SignInError, match="Desktop app"):
        account.connect({"value": "hush"}, nothing, Event())


def test_slack_remembers_the_client_id_only_if_it_worked(
    accounts: dict[Place, Account], settings: SettingsRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = accounts[Card.SLACK]
    with pytest.raises(SlackError):
        account.connect({"value": "not a number"}, nothing, Event())

    def fails(*args: object, **more: object) -> str:
        raise SlackError("no")

    monkeypatch.setattr(accounts_module, "log_in_to_slack", fails)
    with pytest.raises(SlackError):
        account.connect({"value": "12.34"}, nothing, Event())
    assert account.needs_setup()
    monkeypatch.setattr(accounts_module, "log_in_to_slack", lambda *args, **more: "Demo")
    assert account.connect({"value": " 12.34 "}, nothing, Event()) == "Demo"
    assert settings.get(SLACK_CLIENT) == "12.34" and not account.needs_setup()
    assert account.disconnect() and account.needs_setup()


def test_the_slack_form_has_the_settings_of_the_guide() -> None:
    query = parse_qs(urlsplit(NEW_APP_URL).query)
    assert json.loads(query["manifest_json"][0]) == MANIFEST
    guide = (PROJECT_ROOT / "docs" / "slack-setup.md").read_text(encoding="utf-8")
    [block] = re.findall(r"```json\n(.*?)```", guide, re.DOTALL)
    assert json.loads(block) == MANIFEST


def test_a_sign_in_that_was_saved_before_it_failed_is_told_apart(
    accounts: dict[Place, Account], gmail: Store[SignIn], monkeypatch: pytest.MonkeyPatch
) -> None:
    def log_in(*args: object, **more: object) -> str:
        gmail.save(SAVED)
        raise SignInError("no answer")

    monkeypatch.setattr(accounts_module, "log_in_to_gmail", log_in)
    with pytest.raises(SavedButFailedError):
        accounts[Card.MAILS].connect({"value": CLIENT}, nothing, Event())
    with pytest.raises(SignInError):  # the same as before: nothing new was saved
        accounts[Card.MAILS].connect({}, nothing, Event())


def test_calendar_needs_no_file_once_gmail_is_connected(
    accounts: dict[Place, Account], gmail: Store[SignIn], calendar: Store[SignIn]
) -> None:
    account = accounts[Card.CALENDAR]
    assert account.needs_setup() and "calendar-json" in account.steps[2].url
    gmail.saved = SAVED
    assert not account.needs_setup() and "calendar-json" in account.short_steps[0].url
    calendar.saved = SAVED
    assert not account.disconnect(), "ending it at Google would end Gmail too"
    assert calendar.saved is None and gmail.saved == SAVED and "together" in account.not_told


def test_a_calendar_that_cannot_be_read_yet_stays_signed_in(
    accounts: dict[Place, Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    class Off:
        def __init__(self, store: object, token: object) -> None: ...

        def read(self, since: object, until: object) -> None:
            raise CalendarRefusedError("accessNotConfigured")

    asked: list[object] = []
    monkeypatch.setattr(
        accounts_module, "log_in_to_calendar", lambda *args, client, cancelled: asked.append(client)
    )
    monkeypatch.setattr(accounts_module, "GoogleCalendar", Off)
    with pytest.raises(SavedButFailedError) as caught:
        accounts[Card.CALENDAR].connect({"value": CLIENT}, lambda url: None, Event())
    assert getattr(caught.value.__cause__, "reason", "") == "accessNotConfigured"
    assert getattr(asked[0], "client_id", "") == "id-1"


def test_gmail_is_not_ended_at_google_while_the_calendar_needs_it(
    accounts: dict[Place, Account], gmail: Store[SignIn], calendar: Store[SignIn]
) -> None:
    gmail.saved = calendar.saved = SAVED
    assert not accounts[Card.MAILS].disconnect()
    assert gmail.saved is None and calendar.saved == SAVED


def test_the_calendar_forgets_the_account_from_before(
    tmp_path: Path, gmail: Store[SignIn], calendar: Store[SignIn], settings: SettingsRepository
) -> None:
    class Token(AccessToken):
        forgotten = 0

        def forget(self) -> None:
            self.forgotten += 1

    token = Token(calendar)
    account = real_accounts(
        gmail=gmail,
        token=AccessToken(gmail),
        calendar=calendar,
        calendar_token=token,
        sending=Store[SignIn](),
        sending_token=AccessToken(gmail),
        secrets=tmp_path,
        slack=Store[SlackSignIn](),
        github=Store[str](),
        settings=settings,
    )[Card.CALENDAR]
    account.disconnect()
    assert token.forgotten == 1
    with pytest.raises(Exception, match="client"):
        account.connect({}, nothing, Event())
    assert token.forgotten == 2


def test_sending_has_its_own_sign_in_with_the_account_that_is_read(
    accounts: dict[Place, Account],
    gmail: Store[SignIn],
    sending: Store[SignIn],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = accounts[Extra.SENDING]
    assert account.needs_setup() and not account.is_connected()
    gmail.saved = SAVED
    assert not account.needs_setup()
    suggested: list[str] = []

    def log_in(*args: object, account: str, **more: object) -> None:
        suggested.append(account)
        sending.saved = SAVED

    monkeypatch.setattr(accounts_module, "log_in_to_sending", log_in)
    monkeypatch.setattr(AccessToken, "get", lambda self: "access-1")
    monkeypatch.setattr(accounts_module, "account_address", lambda token: "om@home.example")
    account.connect({}, nothing, Event())
    assert suggested == ["om@home.example"] and account.is_connected()
    assert not account.disconnect(), "ending it at Google would end reading too"
    assert sending.saved is None and gmail.saved == SAVED


def test_signing_out_of_gmail_leaves_sending_alone(
    accounts: dict[Place, Account],
    gmail: Store[SignIn],
    sending: Store[SignIn],
) -> None:
    gmail.saved = sending.saved = SAVED
    assert not accounts[Card.MAILS].disconnect()
    assert gmail.saved is None and sending.saved == SAVED
