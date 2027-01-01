"""The only place that talks to Gmail. `send` can reach three addresses, and only reads from Gmail."""

from __future__ import annotations

import json
import ssl
import time
from collections.abc import Callable, Mapping
from http.client import HTTPException
from socket import gaierror
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import ValidationError

from harness.connectors.gmail.inbox import InboxError

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105  (an address, not a secret)
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_URL = "https://gmail.googleapis.com/gmail/v1/users/me/"

_TIMEOUT_S = 20
_RETRY_AFTER_S = (1, 3)
_BUSY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}


class GmailUnreachableError(InboxError):
    def __init__(self) -> None:
        super().__init__("Cannot reach Google. Check your internet connection")


class GmailBusyError(InboxError):
    def __init__(self) -> None:
        super().__init__("Gmail is busy or has seen too many requests. Try again in a minute")


class GmailSignInNeededError(InboxError):
    def __init__(self) -> None:
        super().__init__(
            "Not signed in to Gmail, or the sign-in has ended. Run: uv run harness --login"
        )


class GmailRefusedError(InboxError):
    """`reason` must be a code from Google, such as `accessNotConfigured`, or our own words."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            f"Google refused the request ({reason}). See docs/gmail-setup.md, 'If it does not work'"
        )


class GmailAnswerUnreadableError(InboxError):
    """`problem` must come from `describe`, so that it holds nothing of the answer."""

    def __init__(self, problem: str = "") -> None:
        detail = f" ({problem})" if problem else ""
        super().__init__(f"Google sent an answer that the harness does not understand{detail}")


def describe(error: Exception) -> str:
    """What was wrong with an answer, without quoting it: our own field names and an error code."""
    if not isinstance(error, ValidationError):
        return type(error).__name__
    first = error.errors(include_url=False, include_context=False, include_input=False)[0]
    return f"{'.'.join(map(str, first['loc'])) or 'answer'}: {first['type']}"


class NotFoundError(InboxError):
    """The email was deleted after it was found."""


class _NoRedirects(HTTPRedirectHandler):
    """urllib would send the access token along to the new address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_opener = build_opener(_NoRedirects)

Send = Callable[[Request], bytes]


def send(request: Request) -> bytes:
    """Send one request and return the body. Raises only the errors above."""
    reads_mail = request.get_method() == "GET" and request.full_url.startswith(GMAIL_URL)
    if not reads_mail and request.full_url not in (TOKEN_URL, REVOKE_URL):
        raise ValueError("not a request the Gmail connector may send")
    return transmit(request)


def transmit(request: Request) -> bytes:
    """Without a check of the address: only for a `send` that has one. Tries again if Google is busy.

    Errors are raised outside the `except` blocks, so that no address with search words is attached.
    """
    failure: InboxError = GmailBusyError()
    for wait in (*_RETRY_AFTER_S, None):
        try:
            with _opener.open(request, timeout=_TIMEOUT_S) as response:
                body: bytes = response.read()
                return body
        except HTTPError as error:
            failure = _explain(error)
        except (OSError, HTTPException):  # URLError and timeouts are OSErrors
            failure = GmailUnreachableError()
        if wait is None or not isinstance(failure, GmailBusyError):
            break
        time.sleep(wait)
    raise failure


class UnclearError(InboxError):
    """The request may have worked, although no answer says so."""

    def __init__(self) -> None:
        super().__init__("It is not certain whether the request reached Google")


def transmit_once(request: Request) -> bytes:
    """For a request that must not be done twice: never tried again. Like `transmit`, it does not check the address.
    Raises `UnclearError` unless it is certain that nothing was done."""
    failure: InboxError
    try:
        with _opener.open(request, timeout=_TIMEOUT_S) as response:
            body: bytes = response.read()
            return body
    except HTTPError as error:
        failure = UnclearError() if error.code >= 500 else _explain(error)
    except (OSError, HTTPException) as error:
        failure = GmailUnreachableError() if _never_left(error) else UnclearError()
    raise failure


def _never_left(error: Exception) -> bool:
    """Whether there was no connection yet that the request could have gone through."""
    reason = error.reason if isinstance(error, URLError) else None
    return isinstance(reason, (gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError))


def get_json(send: Send, token: str, path: str, params: Mapping[str, Any]) -> bytes:
    """Read from Gmail. There is no function that writes to it."""
    url = f"{GMAIL_URL}{path}?{urlencode(params, doseq=True)}"
    return send(Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET"))  # noqa: S310


def post_form(send: Send, url: str, fields: Mapping[str, str]) -> bytes:
    """For signing in and out only."""
    return send(Request(url, data=urlencode(fields).encode(), method="POST"))  # noqa: S310


def _explain(error: HTTPError) -> InboxError:
    reason = _reason(error)
    if error.code == 429 or error.code >= 500 or reason in _BUSY_REASONS:
        return GmailBusyError()
    if error.code == 401 and reason != "invalid_client":
        return GmailSignInNeededError()
    if reason == "invalid_grant":  # the refresh token expired or was revoked
        return GmailSignInNeededError()
    if error.code == 404:
        return NotFoundError()
    return GmailRefusedError(reason or f"HTTP {error.code}")


def _reason(error: HTTPError) -> str:
    """Google's short code for the problem. Its longer message can quote the request."""
    try:
        problem = json.loads(error.read())["error"]
        reason = problem if isinstance(problem, str) else problem["errors"][0]["reason"]
    except (OSError, HTTPException, ValueError, LookupError, TypeError):
        return ""
    is_code = isinstance(reason, str) and reason.isascii() and reason.replace("_", "").isalnum()
    return reason[:60] if is_code else ""
