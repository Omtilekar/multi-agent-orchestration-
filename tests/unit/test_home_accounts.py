"""Connecting accounts from the Profile page, with made-up stores and sign-ins."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from harness.api.home import accounts as accounts_module
from harness.api.home.accounts import SLACK_CLIENT, Account, real_accounts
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
def slack() -> Store[SlackSignIn]:
    return Store()


@pytest.fixture
def settings(tmp_path: Path) -> SettingsRepository:
    return SettingsRepository(Database(tmp_path / "test.db"))


@pytest.fixture
def accounts(
    tmp_path: Path,
    gmail: Store[SignIn],
    slack: Store[SlackSignIn],
    settings: SettingsRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[Card, Account]:
    monkeypatch.delenv("HARNESS_SLACK_CLIENT_ID", raising=False)
    return real_accounts(
        gmail=gmail,
        token=AccessToken(gmail),
        secrets=tmp_path,
        slack=slack,
        github=Store[str](),
        settings=settings,
    )


def nothing(url: str) -> None:
    pass


def test_gmail_uses_the_chosen_file_or_the_client_from_before(
    accounts: dict[Card, Account], gmail: Store[SignIn], monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[str] = []

    def log_in(
        folder: Path, store: object, browser: Callable[[str], object], *, client: SignIn
    ) -> str:
        used.append(client.client_id)
        return "om@home.example"

    monkeypatch.setattr(accounts_module, "log_in_to_gmail", log_in)
    account = accounts[Card.MAILS]
    assert account.needs_setup() and not account.is_connected()
    assert account.connect({"value": CLIENT}, nothing) == "om@home.example"
    gmail.save(SAVED)
    assert account.is_connected() and not account.needs_setup()
    account.connect({}, nothing)
    assert used == ["id-1", "id-2"]
    with pytest.raises(SignInError, match="Desktop app"):
        account.connect({"value": "hush"}, nothing)


def test_slack_remembers_the_client_id_only_if_it_worked(
    accounts: dict[Card, Account], settings: SettingsRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = accounts[Card.SLACK]
    with pytest.raises(SlackError):
        account.connect({"value": "not a number"}, nothing)

    def fails(*args: object) -> str:
        raise SlackError("no")

    monkeypatch.setattr(accounts_module, "log_in_to_slack", fails)
    with pytest.raises(SlackError):
        account.connect({"value": "12.34"}, nothing)
    assert account.needs_setup()
    monkeypatch.setattr(accounts_module, "log_in_to_slack", lambda *args: "Demo")
    assert account.connect({"value": " 12.34 "}, nothing) == "Demo"
    assert settings.get(SLACK_CLIENT) == "12.34" and not account.needs_setup()
    assert account.disconnect() and account.needs_setup()


def test_the_slack_form_has_the_settings_of_the_guide() -> None:
    query = parse_qs(urlsplit(NEW_APP_URL).query)
    assert json.loads(query["manifest_json"][0]) == MANIFEST
    guide = (PROJECT_ROOT / "docs" / "slack-setup.md").read_text(encoding="utf-8")
    [block] = re.findall(r"```json\n(.*?)```", guide, re.DOTALL)
    assert json.loads(block) == MANIFEST
