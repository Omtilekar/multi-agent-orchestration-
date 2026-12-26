"""Signs in for sending mail, apart from Gmail, so that the sign-in for reading stays read-only."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Event

from harness.connectors.gmail.auth import (
    AccessToken,
    DesktopClient,
    log_in_apart,
    log_out_apart,
)
from harness.connectors.gmail.credentials import SignInStore, WindowsSignInStore
from harness.connectors.gmail.google import Send
from harness.connectors.outbox.google import send, sign_in_errors

SCOPE = "https://www.googleapis.com/auth/gmail.send"
"""Can send mail, but not read, change or delete any. Never ask for another."""

ENTRY = "local-harness/gmail-send"


def sending_store() -> SignInStore:
    return WindowsSignInStore(ENTRY)


def sending_token(store: SignInStore) -> AccessToken:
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
    account: str = "",
) -> None:
    """Let the user sign in, and store the result. `others` are the other sign-ins at Google, and `account` the address
    that Google should suggest."""
    refusal = "Google did not grant exactly 'send email'. Sign in again and allow that box"
    with sign_in_errors():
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
            account=account,
        )


def log_out(store: SignInStore, others: Sequence[SignInStore], send: Send = send) -> bool:
    """Returns False if Google was not told, because that would end the `others` too."""
    with sign_in_errors():
        return log_out_apart(store, others, send)
