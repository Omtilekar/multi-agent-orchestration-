"""The only place that can send mail. It has one request besides signing in and out: send one message."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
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
    UnclearError,
    transmit,
    transmit_once,
)
from harness.connectors.gmail.inbox import InboxError

SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


class OutboxError(Exception):
    """The message says whether the reply was sent, and holds nothing of it."""


class OutboxSignInNeededError(OutboxError):
    def __init__(self) -> None:
        super().__init__(
            "Not sent: the sign-in for sending is missing or has ended. Open Profile and connect it"
        )


class MaybeSentError(OutboxError):
    def __init__(self) -> None:
        super().__init__(
            "Nobody can say for certain whether the reply was sent. Look under Sent in Gmail before you send it again"
        )


def send(request: Request) -> bytes:
    """Send one request and return the body. A message is never tried twice."""
    method, url = request.get_method(), request.full_url
    if method == "POST" and url == SEND_URL:
        return transmit_once(request)
    if method == "POST" and url in (TOKEN_URL, REVOKE_URL):
        return transmit(request)
    raise ValueError("not a request that sending mail needs")


def send_message(send: Send, token: str, message: str) -> None:
    """`message` is JSON."""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    send(Request(SEND_URL, data=message.encode(), headers=headers, method="POST"))


@contextmanager
def outbox_errors() -> Iterator[None]:
    """The sign-in and the transport are shared with Gmail, but their errors speak of reading."""
    failure: OutboxError
    try:
        yield
        return
    except UnclearError:
        failure = MaybeSentError()
    except GmailUnreachableError:
        failure = OutboxError("Not sent: cannot reach Google. Check your internet connection")
    except GmailBusyError:
        failure = OutboxError("Not sent: Gmail is busy. Try again in a few minutes")
    except GmailSignInNeededError:
        failure = OutboxSignInNeededError()
    except NotFoundError:
        failure = OutboxError(
            "Not sent: Gmail does not find the conversation. Connect sending with the same account as Gmail"
        )
    except GmailRefusedError as error:
        failure = OutboxError(f"Not sent: Google refused it ({error.reason})")
    except GmailAnswerUnreadableError:  # only signing in reads an answer
        failure = OutboxError("Not sent: Google's answer to the sign-in makes no sense")
    raise failure


@contextmanager
def sign_in_errors() -> Iterator[None]:
    try:
        yield
        return
    except InboxError as error:  # already in plain words
        failure = OutboxError(str(error))
    raise failure
