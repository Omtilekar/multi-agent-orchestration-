"""Signs in to Google Calendar, apart from Gmail, so that the sign-in for mail stays read-only."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Event

from harness.connectors.calendar.google import calendar_errors, send
from harness.connectors.gmail.auth import (
    AccessToken,
    DesktopClient,
    log_in_apart,
    log_out_apart,
)
from harness.connectors.gmail.credentials import SignInStore, WindowsSignInStore
from harness.connectors.gmail.google import Send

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
    others: Sequence[SignInStore],
    open_browser: Callable[[str], object],
    send: Send = send,
    *,
    client: DesktopClient | None = None,
    cancelled: Event | None = None,
) -> None:
    """Let the user sign in, and store the result. `others` are the other sign-ins at Google."""
    refusal = "Google did not grant exactly the permission for your events. Sign in again and allow that box"
    with calendar_errors():
        log_in_apart(
            folder,
            store,
            others,
            SCOPE,
            refusal,
            open_browser,
            send,
            client=client,
            cancelled=cancelled,
        )


def log_out(store: SignInStore, others: Sequence[SignInStore], send: Send = send) -> bool:
    """Returns False if Google was not told, because that would end the `others` too."""
    with calendar_errors():
        return log_out_apart(store, others, send)
