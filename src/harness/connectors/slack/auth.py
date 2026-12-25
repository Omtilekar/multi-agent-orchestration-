"""Signs in to Slack with its flow for desktop apps: browser, loopback address and PKCE, without a secret."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
from collections.abc import Callable, Mapping
from typing import Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.credential_manager import (
    CredentialManagerError,
    delete_entry,
    read_entry,
    write_entry,
)
from harness.connectors.gmail import InboxError
from harness.connectors.gmail.auth import Loopback
from harness.connectors.slack.api import Send, SlackModel, SlackSignInNeededError, post, send
from harness.connectors.slack.workspace import SlackError

SCOPES = (
    "channels:history",
    "channels:read",
    "groups:history",
    "groups:read",
    "im:history",
    "im:read",
    "mpim:history",
    "mpim:read",
    "users:read",
)
"""The only permissions the harness asks for. All of them only read. Never add one that writes."""

PORT = 21823
REDIRECT_URL = f"http://localhost:{PORT}"
"""Slack only comes back to the exact address in the app's settings: docs/slack-setup.md has it too."""

MANIFEST = {
    "display_information": {
        "name": "local-harness",
        "description": "Reads my messages on my own PC. Cannot post.",
    },
    "oauth_config": {
        "redirect_urls": [REDIRECT_URL],
        "scopes": {"user": list(SCOPES)},
        "pkce_enabled": True,
    },
    "settings": {
        "org_deploy_enabled": False,
        "socket_mode_enabled": False,
        "token_rotation_enabled": False,
    },
}
"""The settings of the user's own Slack app. docs/slack-setup.md has them too."""

NEW_APP_URL = "https://api.slack.com/apps?" + urlencode(
    {"new_app": 1, "manifest_json": json.dumps(MANIFEST)}
)
"""Slack's own form for a new app, with these settings filled in."""

ENTRY = "local-harness/slack"
CLIENT_ID = "HARNESS_SLACK_CLIENT_ID"
_CONSENT_URL = "https://slack.com/oauth/v2/authorize"
_NOT_ENDED = "The access could not be ended: remove the app in Slack yourself"
_IMPLIED = {"identify"}  # Slack may add it to a user's token; it only tells who the user is


class SlackSignInError(SlackError):
    """Signing in did not work. The message tells the user what to do."""


class SlackSignIn(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    token: str = Field(min_length=1, repr=False)


class SlackSignInStore(Protocol):
    def load(self) -> SlackSignIn | None: ...

    def save(self, sign_in: SlackSignIn) -> None: ...

    def delete(self) -> None: ...


class WindowsSlackStore:
    """In Windows Credential Manager, encrypted for the Windows user."""

    def __init__(self, entry: str = ENTRY) -> None:
        self._entry = entry

    def load(self) -> SlackSignIn | None:
        try:
            blob = read_entry(self._entry)
        except CredentialManagerError as error:
            raise SlackSignInError(str(error)) from None
        try:
            return SlackSignIn.model_validate_json(blob) if blob else None
        except ValidationError:  # written by another version: sign in again
            return None

    def save(self, sign_in: SlackSignIn) -> None:
        try:
            write_entry(self._entry, sign_in.model_dump_json().encode(), user="slack")
        except CredentialManagerError as error:
            raise SlackSignInError(str(error)) from None

    def delete(self) -> None:
        try:
            delete_entry(self._entry)
        except CredentialManagerError as error:
            raise SlackSignInError(str(error)) from None


class _User(SlackModel):
    access_token: str = Field(min_length=1, repr=False)
    scope: str = ""


class _Team(SlackModel):
    name: str = "your workspace"


class _Tokens(SlackModel):
    authed_user: _User
    team: _Team | None = None


def client_id(env: Mapping[str, str] | None = None) -> str:
    """The ID of the user's own Slack app. It is not a secret."""
    source = os.environ if env is None else env
    value = source.get(CLIENT_ID, "").strip()
    if not value.replace(".", "").isdecimal():
        raise SlackSignInError(
            f"Set {CLIENT_ID} in .env to the Client ID of your Slack app. See docs/slack-setup.md"
        )
    return value


def log_in(
    client: str,
    store: SlackSignInStore,
    open_browser: Callable[[str], object],
    send: Send = send,
    *,
    cancelled: threading.Event | None = None,
) -> str:
    """Let the user sign in, store the result and return the name of the workspace."""
    store.load()  # if that fails, the sign-in could not be saved either
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32)
    try:
        with Loopback(state, PORT) as loopback:
            open_browser(_consent_url(client, verifier, state))
            code = loopback.wait(cancelled)
    except InboxError as error:  # cancelled, or nobody came
        raise SlackSignInError(str(error)) from None
    except OSError:
        raise SlackSignInError(
            f"Another program uses port {PORT}, which the sign-in needs. Close it and try again"
        ) from None
    fields = {
        "client_id": client,
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": REDIRECT_URL,
    }
    tokens = post(send, "oauth.v2.access", fields, _Tokens)
    granted = set(tokens.authed_user.scope.split(",")) - _IMPLIED
    if granted != set(SCOPES):
        ended = _revoke(send, tokens.authed_user.access_token)
        raise SlackSignInError(
            "Slack did not grant exactly the reading permissions that the harness needs. Compare the User Token"
            " Scopes of your Slack app with docs/slack-setup.md, and sign in again"
            + ("" if ended else f". {_NOT_ENDED}")
        )
    try:
        store.save(SlackSignIn(token=tokens.authed_user.access_token))
    except SlackError as error:  # else the token would stay valid with nobody knowing it
        ended = _revoke(send, tokens.authed_user.access_token)
        raise SlackSignInError(str(error) if ended else f"{error}. {_NOT_ENDED}") from None
    return tokens.team.name if tokens.team else "your workspace"


def log_out(store: SlackSignInStore, send: Send = send) -> bool:
    """Forget the sign-in here and at Slack. Returns False if Slack could not be told."""
    sign_in = store.load()
    store.delete()
    return sign_in is None or _revoke(send, sign_in.token)


def _revoke(send: Send, token: str) -> bool:
    try:
        post(send, "auth.revoke", {}, SlackModel, token)
    except SlackSignInNeededError:  # it had ended already
        return True
    except SlackError:
        return False
    return True


def _consent_url(client: str, verifier: str, state: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": client,
        "user_scope": ",".join(SCOPES),  # not `scope`, which would add a bot to the workspace
        "redirect_uri": REDIRECT_URL,
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    return f"{_CONSENT_URL}?{urlencode(query)}"
