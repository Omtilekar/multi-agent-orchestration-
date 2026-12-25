"""The only place that talks to Slack. It can call five methods that read, and two for signing in and out."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict, ValidationError

from harness.connectors.slack.workspace import SlackError

API_URL = "https://slack.com/api/"
READ_METHODS = frozenset(
    {
        "auth.test",
        "conversations.history",
        "conversations.replies",
        "users.conversations",
        "users.info",
    }
)
"""None of them changes anything. Never add one that does."""
SIGN_IN_METHODS = frozenset({"oauth.v2.access", "auth.revoke"})

_TIMEOUT_S = 20
_TRIES = 3
_MAX_WAIT_S = 60
"""Slack allows about 50 calls of a method per minute, and says how long to wait after that."""
_SIGNED_OUT = {
    "account_inactive",
    "invalid_auth",
    "not_authed",
    "token_expired",
    "token_revoked",
}


class SlackUnreachableError(SlackError):
    def __init__(self) -> None:
        super().__init__("Cannot reach Slack. Check your internet connection")


class SlackBusyError(SlackError):
    def __init__(self) -> None:
        super().__init__("Slack is busy or has seen too many requests. Try again in a minute")


class SlackSignInNeededError(SlackError):
    def __init__(self) -> None:
        super().__init__(
            "Not signed in to Slack, or the sign-in has ended. Run: uv run harness --login slack"
        )


class SlackRefusedError(SlackError):
    """`reason` must be a code from Slack, such as `missing_scope`, or our own words."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            f"Slack refused the request ({reason}). See docs/slack-setup.md, 'If it does not work'"
        )


class SlackAnswerUnreadableError(SlackError):
    def __init__(self) -> None:
        super().__init__("Slack sent an answer that the harness does not understand")


class SlackModel(BaseModel):
    """Part of an answer from Slack."""

    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)


class _Status(SlackModel):
    ok: bool
    error: str = ""


class _NoRedirects(HTTPRedirectHandler):
    """urllib would send the token along to the new address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_opener = build_opener(_NoRedirects)

Send = Callable[[Request], bytes]


def send(request: Request) -> bytes:
    """Send one request and return the body. Raises only the errors above."""
    address, _, _ = request.full_url.partition("?")
    method = address.removeprefix(API_URL)
    allowed = READ_METHODS if request.get_method() == "GET" else SIGN_IN_METHODS
    if not address.startswith(API_URL) or method not in allowed:
        raise ValueError("not a request the Slack connector may send")
    failure: SlackError = SlackBusyError()
    for attempt in range(1, _TRIES + 1):
        wait = float(attempt)
        try:
            with _opener.open(request, timeout=_TIMEOUT_S) as response:
                body: bytes = response.read()
                return body
        except HTTPError as error:
            if error.code != 429 and error.code < 500:
                failure = SlackRefusedError(f"HTTP {error.code}")
                break
            failure = SlackBusyError()
            asked = error.headers.get("Retry-After", "")
            wait = float(asked) if asked.isdecimal() else wait
        except (OSError, HTTPException):  # URLError and timeouts are OSErrors
            failure = SlackUnreachableError()
            break
        if wait > _MAX_WAIT_S or attempt == _TRIES:
            break
        time.sleep(wait)
    raise failure  # out here, so that no address is attached


def read[Answer: SlackModel](
    send: Send, token: str, method: str, params: Mapping[str, Any], shape: type[Answer]
) -> Answer:
    """Call a method that reads."""
    url = f"{API_URL}{method}?{urlencode(params)}"
    request = Request(url, headers={"Authorization": f"Bearer {token}"}, method="GET")  # noqa: S310
    return _parse(send(request), shape)


def post[Answer: SlackModel](
    send: Send, method: str, fields: Mapping[str, str], shape: type[Answer], token: str = ""
) -> Answer:
    """For signing in and out only."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = Request(  # noqa: S310
        f"{API_URL}{method}", data=urlencode(fields).encode(), headers=headers, method="POST"
    )
    return _parse(send(request), shape)


def _parse[Answer: SlackModel](body: bytes, shape: type[Answer]) -> Answer:
    """Slack reports most failures as `{"ok": false, "error": code}` with HTTP 200."""
    try:
        status = _Status.model_validate_json(body)
        if status.ok:
            return shape.model_validate_json(body)
    except ValidationError:
        raise SlackAnswerUnreadableError from None
    if status.error in _SIGNED_OUT:
        raise SlackSignInNeededError
    if status.error == "ratelimited":
        raise SlackBusyError
    is_code = status.error.isascii() and status.error.replace("_", "").isalnum()
    raise SlackRefusedError(status.error[:60] if is_code else "unknown reason")
