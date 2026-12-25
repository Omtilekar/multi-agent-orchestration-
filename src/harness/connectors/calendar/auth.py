"""Signs in to Google Calendar, apart from Gmail, so that the sign-in for mail stays read-only."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import Event

from harness.connectors.calendar.google import calendar_errors, send
from harness.connectors.gmail.auth import (
    AccessToken,
    DesktopClient,
    SignInError,
    ask_user,
    read_client_file,
    revoke,
)
from harness.connectors.gmail.credentials import SignIn, SignInStore, WindowsSignInStore
from harness.connectors.gmail.google import GmailAnswerUnreadableError, Send

SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
"""Events of the user's own calendars. Google has no narrower permission that can add one to the main
calendar. It would also allow changing and deleting, so `google.send` refuses both."""

ENTRY = "local-harness/calendar"


def calendar_store() -> SignInStore:
    return WindowsSignInStore(ENTRY)


def calendar_token(store: SignInStore) -> AccessToken:
    return AccessToken(store, send)


def log_in(
    folder: Path,
    store: SignInStore,
    gmail: SignInStore,
    open_browser: Callable[[str], object],
    send: Send = send,
    *,
    client: DesktopClient | None = None,
    cancelled: Event | None = None,
) -> None:
    """Let the user sign in, and store the result. Without a `client`, that of the last sign-in or of Gmail is used,
    as its file may be deleted by now, or else the file in `folder`."""
    with calendar_errors():
        in_gmail = gmail.load()
        access = client or store.load() or in_gmail or read_client_file(folder)
        tokens = ask_user(access, SCOPE, open_browser, send, cancelled)
        if tokens.scope.split() != [SCOPE]:
            if in_gmail is None:  # see `log_out`
                revoke(send, tokens.access_token)
            raise SignInError(
                "Google did not grant exactly the permission for your events. Sign in again and allow that box"
            )
        if not tokens.refresh_token:
            raise GmailAnswerUnreadableError
        store.save(
            SignIn(
                client_id=access.client_id,
                client_secret=access.client_secret,
                refresh_token=tokens.refresh_token,
            )
        )


def log_out(store: SignInStore, gmail: SignInStore, send: Send = send) -> bool:
    """Forget the sign-in here, and at Google too if Gmail is not connected: Google ends all permissions of
    an app together, which would sign the user out of Gmail. Returns False if Google was not told."""
    with calendar_errors():
        sign_in = store.load()
        store.delete()
        if sign_in is None:
            return True
        return gmail.load() is None and revoke(send, sign_in.refresh_token)
