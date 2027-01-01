"""Connecting Gmail, Slack and GitHub from the Profile page, with the sign-ins of the connectors."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from threading import Event

from harness.connectors.calendar import CalendarError, GoogleCalendar
from harness.connectors.calendar import log_in as log_in_to_calendar
from harness.connectors.calendar import log_out as log_out_of_calendar
from harness.connectors.github import NEW_TOKEN_URL, TokenStore
from harness.connectors.github import log_in as log_in_to_github
from harness.connectors.gmail import AccessToken, InboxError
from harness.connectors.gmail import log_in as log_in_to_gmail
from harness.connectors.gmail import log_out as log_out_of_gmail
from harness.connectors.gmail.auth import account_address, has_client_file, read_client
from harness.connectors.gmail.credentials import SignInStore
from harness.connectors.outbox import log_in as log_in_to_sending
from harness.connectors.outbox import log_out as log_out_of_sending
from harness.connectors.slack import SlackError, client_id
from harness.connectors.slack import log_in as log_in_to_slack
from harness.connectors.slack import log_out as log_out_of_slack
from harness.connectors.slack.auth import CLIENT_ID, NEW_APP_URL, SlackSignInStore
from harness.schemas import Card
from harness.storage import SettingsRepository

SLACK_CLIENT = "slack_client_id"


class Extra(StrEnum):
    """What the user can connect and that has no card."""

    SENDING = "sending"


type Place = Card | Extra

type OpenBrowser = Callable[[str], object]


class SavedButFailedError(Exception):
    """The new sign-in is saved, but something after that failed. `__cause__` says what."""


@dataclass(frozen=True)
class Step:
    text: str
    link: str | None = None
    url: str = ""


@dataclass(frozen=True)
class Account:
    card: Place
    address: str
    """Of its page, below /profile/."""
    name: str
    about: str
    button: str
    is_connected: Callable[[], bool]
    needs_setup: Callable[[], bool]
    """Whether the user has to do the steps first."""
    connect: Callable[[Mapping[str, str], OpenBrowser, Event], str]
    """Gets what the user filled in, and an event that ends the waiting. Returns the name of the account."""
    disconnect: Callable[[], bool]
    """Returns False if the other side could not be told."""
    steps: tuple[Step, ...]
    field: str
    """The name of what the user fills in, such as "Client ID"."""
    short_steps: tuple[Step, ...] = ()
    """What to do if no setup is needed."""
    is_file: bool = False
    is_secret: bool = False
    not_told: str = ""
    """What to say if the other side was not told. There is a general text for it."""
    end_url: str = ""
    """Where the user can end the access on the other side."""


_AT_GOOGLE = (
    "Google itself still lists the access. You can end it there with the link below, but that ends reading mail,"
    " sending replies and Google Calendar together."
)

_GMAIL = (
    Step(
        "Open Google's setup page with the Gmail account that you want to see here. Create a project with any"
        " name. If Google asks for the kind, choose Desktop app.",
        "Open Google's setup page",
        "https://console.cloud.google.com/auth/overview/personal?clientType=desktop",
    ),
    Step("Click Continue, then Download JSON. Google shows this file only once."),
    Step(
        "Switch on the Gmail API for the same project.",
        "Open the Gmail API page",
        "https://console.cloud.google.com/apis/library/gmail.googleapis.com",
    ),
    Step("Choose the downloaded file here. Then sign in with the same account."),
)
_CALENDAR_API = Step(
    "Switch on the Google Calendar API, in the same project as the Gmail API.",
    "Open the Google Calendar API page",
    "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com",
)
_CALENDAR = (*_GMAIL[:2], _CALENDAR_API, _GMAIL[3])
_SLACK = (
    Step(
        "Open Slack's page for a new app. Everything is filled in: pick your workspace and create the app.",
        "Open Slack's page",
        NEW_APP_URL,
    ),
    Step("On the page Basic Information, copy the Client ID. You do not need the Client Secret."),
    Step("Paste the Client ID here. Then choose your workspace and allow the app."),
)
_GITHUB = (
    Step(
        "Open GitHub's page for a new token. The name and the permissions are filled in, and all of them only"
        " read.",
        "Open GitHub's page",
        NEW_TOKEN_URL,
    ),
    Step("Under Repository access, choose All repositories."),
    Step("Click Generate token, copy the token and paste it here."),
)


def real_accounts(
    *,
    gmail: SignInStore,
    token: AccessToken,
    calendar: SignInStore,
    calendar_token: AccessToken,
    sending: SignInStore,
    sending_token: AccessToken,
    secrets: Path,
    slack: SlackSignInStore,
    github: TokenStore,
    settings: SettingsRepository,
    forget_github_page: Callable[[], None] = lambda: None,
) -> dict[Place, Account]:
    """`token` reads mail, `calendar_token` the calendar, and `sending_token` sends replies: they must not go on with the account from before.
    `forget_github_page` deletes the last page of the daily GitHub update."""

    def known_slack_app() -> str | None:
        try:
            return settings.get(SLACK_CLIENT) or client_id()
        except SlackError:
            return None

    def is_shared() -> bool:
        """Whether signing out of Gmail at Google would end another sign-in there."""
        return any(store.load() for store in (calendar, sending))

    def connect_gmail(form: Mapping[str, str], open_browser: OpenBrowser, cancelled: Event) -> str:
        saved = gmail.load()
        client = read_client(form["value"]) if form.get("value", "").strip() else saved
        try:
            return log_in_to_gmail(
                secrets,
                gmail,
                open_browser,
                client=client,
                cancelled=cancelled,
                shared=is_shared(),
            )
        except Exception as error:  # such as when the Gmail API is not switched on
            if gmail.load() != saved:
                raise SavedButFailedError from error
            raise
        finally:
            token.forget()

    def disconnect_gmail() -> bool:
        try:
            return log_out_of_gmail(gmail, shared=is_shared())
        finally:
            token.forget()

    def connect_calendar(
        form: Mapping[str, str], open_browser: OpenBrowser, cancelled: Event
    ) -> str:
        client = read_client(form["value"]) if form.get("value", "").strip() else None
        try:
            log_in_to_calendar(
                secrets,
                calendar,
                [gmail, sending],
                open_browser,
                client=client,
                cancelled=cancelled,
            )
        finally:
            calendar_token.forget()
        now = datetime.now().astimezone()
        try:
            GoogleCalendar(calendar, token=calendar_token).read(now, now + timedelta(days=1))
        except CalendarError as error:  # such as when the Calendar API is not switched on
            raise SavedButFailedError from error
        return "your Google account"

    def disconnect_calendar() -> bool:
        try:
            return log_out_of_calendar(calendar, [gmail, sending])
        finally:
            calendar_token.forget()

    def connect_sending(
        form: Mapping[str, str], open_browser: OpenBrowser, cancelled: Event
    ) -> str:
        client = read_client(form["value"]) if form.get("value", "").strip() else None
        try:
            mailbox = account_address(token.get())
        except InboxError:  # the user can still pick the account at Google
            mailbox = ""
        try:
            log_in_to_sending(
                secrets,
                sending,
                [gmail, calendar],
                open_browser,
                client=client,
                cancelled=cancelled,
                account=mailbox,
            )
        finally:
            sending_token.forget()
        return "your Google account"

    def disconnect_sending() -> bool:
        try:
            return log_out_of_sending(sending, [gmail, calendar])
        finally:
            sending_token.forget()

    def connect_slack(form: Mapping[str, str], open_browser: OpenBrowser, cancelled: Event) -> str:
        app = client_id({CLIENT_ID: form.get("value", "").strip() or known_slack_app() or ""})
        workspace = log_in_to_slack(app, slack, open_browser, cancelled=cancelled)
        settings.set(SLACK_CLIENT, app)  # now that it is known to work
        return workspace

    def disconnect_slack() -> bool:
        told = log_out_of_slack(slack)
        settings.delete(SLACK_CLIENT)  # so that another app can be used
        return told

    def disconnect_github() -> bool:
        github.delete()
        forget_github_page()
        return False  # GitHub has no way to end this kind of token from here

    return _by_card(
        Account(
            Card.MAILS,
            "gmail",
            "Gmail",
            "Reads your mail. This sign-in cannot send, delete or change anything.",
            "Sign in with Google",
            lambda: gmail.load() is not None,
            lambda: gmail.load() is None and not has_client_file(secrets),
            connect_gmail,
            disconnect_gmail,
            _GMAIL,
            "The downloaded file",
            is_file=True,
            not_told=_AT_GOOGLE,
            end_url="https://myaccount.google.com/connections",
        ),
        Account(
            Extra.SENDING,
            "sending",
            "Sending replies",
            "Sends a reply after you have checked it and said yes. It cannot read, change or delete mail.",
            "Sign in with Google",
            lambda: sending.load() is not None,
            lambda: (
                not (sending.load() or gmail.load() or calendar.load() or has_client_file(secrets))
            ),
            connect_sending,
            disconnect_sending,
            _GMAIL,
            "The downloaded file",
            short_steps=(
                Step(
                    "Sign in with the same account as for Gmail, and allow the app to send email."
                ),
            ),
            is_file=True,
            not_told=_AT_GOOGLE,
            end_url="https://myaccount.google.com/connections",
        ),
        Account(
            Card.SLACK,
            "slack",
            "Slack",
            "Reads the channels and direct messages that you can read. It cannot post or change anything.",
            "Sign in with Slack",
            lambda: slack.load() is not None,
            lambda: known_slack_app() is None,
            connect_slack,
            disconnect_slack,
            _SLACK,
            "Client ID",
            end_url="https://slack.com/apps/manage",
        ),
        Account(
            Card.GITHUB,
            "github",
            "GitHub",
            "Reads issues, pull requests and checks. It cannot comment, merge or change anything.",
            "Connect GitHub",
            lambda: github.load() is not None,
            lambda: True,  # there is nothing to sign in with but a new token
            lambda form, _, __: log_in_to_github(form.get("value", "").strip(), github),
            disconnect_github,
            _GITHUB,
            "Token",
            is_secret=True,
            end_url="https://github.com/settings/personal-access-tokens",
        ),
        Account(
            Card.CALENDAR,
            "calendar",
            "Google Calendar",
            "Reads your events, and adds one when you click Add. It never changes or deletes any.",
            "Sign in with Google",
            lambda: calendar.load() is not None,
            lambda: not (calendar.load() or gmail.load() or has_client_file(secrets)),
            connect_calendar,
            disconnect_calendar,
            _CALENDAR,
            "The downloaded file",
            short_steps=(_CALENDAR_API, Step("Then sign in with the same account as for Gmail.")),
            is_file=True,
            not_told=_AT_GOOGLE,
            end_url="https://myaccount.google.com/connections",
        ),
    )


def fake_accounts(accounts: Mapping[Place, Account]) -> dict[Place, Account]:
    """For `--fake`: the same pages, but nothing is opened, sent or saved."""
    connected = set(accounts)

    def fake(card: Place, account: Account) -> Account:
        def connect(form: Mapping[str, str], open_browser: OpenBrowser, cancelled: Event) -> str:
            connected.add(card)
            return "a made-up account"

        def disconnect() -> bool:
            connected.discard(card)
            return True

        return replace(
            account,
            is_connected=lambda: card in connected,
            needs_setup=lambda: True,
            connect=connect,
            disconnect=disconnect,
        )

    return {card: fake(card, account) for card, account in accounts.items()}


def _by_card(*accounts: Account) -> dict[Place, Account]:
    return {account.card: account for account in accounts}
