"""Signs in to Google Calendar, apart from Gmail, so that the sign-in for mail stays read-only."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from harness.connectors.calendar.google import calendar_errors, send
from harness.connectors.gmail.auth import (
    DesktopClient,
    SignInError,
    ask_user,
    read_client,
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


def log_in(
    folder: Path,
    store: SignInStore,
    gmail: SignInStore,
    open_browser: Callable[[str], object],
    send: Send = send,
) -> None:
    """Let the user sign in, and store the result. Uses the Google client of Gmail if there is one, as its
    file may be deleted by now."""
    with calendar_errors():
        known = gmail.load()
        client = (
            DesktopClient(client_id=known.client_id, client_secret=known.client_secret)
            if known
            else read_client(folder)
        )
        tokens = ask_user(client, SCOPE, open_browser, send)
        if tokens.scope.split() != [SCOPE]:
            if known is None:  # see `log_out`
                revoke(send, tokens.access_token)
            raise SignInError(
                "Google did not grant exactly the permission for your events. Sign in again and allow that box"
            )
        if not tokens.refresh_token:
            raise GmailAnswerUnreadableError
        store.save(
            SignIn(
                client_id=client.client_id,
                client_secret=client.client_secret,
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
