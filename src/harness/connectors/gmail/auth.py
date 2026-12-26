"""Signs in to Gmail with Google's flow for desktop apps: browser, loopback address and PKCE."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
from urllib.parse import parse_qs, urlencode, urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.gmail.credentials import SignIn, SignInStore
from harness.connectors.gmail.google import (
    REVOKE_URL,
    TOKEN_URL,
    GmailAnswerUnreadableError,
    GmailRefusedError,
    GmailSignInNeededError,
    Send,
    get_json,
    post_form,
    send,
)
from harness.connectors.gmail.inbox import InboxError
from harness.storage.database import PROJECT_ROOT

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
"""The only permission for mail. Never add another."""

_CONSENT_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_WAIT_FOR_USER_S = 300
_RENEW_EARLY_S = 60


class SignInError(InboxError):
    """Signing in did not work. The message tells the user what to do."""


class _GoogleModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)


class DesktopClient(_GoogleModel):
    """The user's own access at Google. `SignIn` keeps the same two for later."""

    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1, repr=False)


class _ClientFile(_GoogleModel):
    installed: DesktopClient  # the addresses in the file are ignored


class Tokens(_GoogleModel):
    access_token: str = Field(min_length=1, repr=False)
    expires_in: float
    refresh_token: str | None = Field(default=None, repr=False)
    scope: str = ""


class _Profile(_GoogleModel):
    emailAddress: str = Field(repr=False)  # noqa: N815  (Google's name)


class AccessToken:
    """Gets a short-lived token when needed and keeps it in memory only. Safe to share by threads."""

    def __init__(self, store: SignInStore, send: Send = send) -> None:
        self._store = store
        self._send = send
        self._lock = threading.Lock()
        self._token = ""
        self._good_until = 0.0

    def get(self) -> str:
        with self._lock:
            if time.monotonic() >= self._good_until:
                self._renew()
            return self._token

    def forget(self) -> None:
        """Start with the saved sign-in again, because it has changed."""
        with self._lock:
            self._token, self._good_until = "", 0.0

    def _renew(self) -> None:
        sign_in = self._store.load()
        if sign_in is None:
            raise GmailSignInNeededError
        tokens = _request_tokens(
            self._send,
            {
                "grant_type": "refresh_token",
                "client_id": sign_in.client_id,
                "client_secret": sign_in.client_secret,
                "refresh_token": sign_in.refresh_token,
            },
        )
        self._token = tokens.access_token
        self._good_until = time.monotonic() + tokens.expires_in - _RENEW_EARLY_S


def secrets_dir(env: Mapping[str, str] | None = None) -> Path:
    """HARNESS_SECRETS_DIR. A relative folder starts at the project root."""
    source = os.environ if env is None else env
    return PROJECT_ROOT / (source.get("HARNESS_SECRETS_DIR") or "secrets")


def log_in(
    folder: Path,
    store: SignInStore,
    open_browser: Callable[[str], object],
    send: Send = send,
    *,
    client: DesktopClient | SignIn | None = None,
    cancelled: threading.Event | None = None,
    shared: bool = False,
) -> str:
    """Let the user sign in, store the result and return the address of the account. Without a `client`, the
    file in `folder` is used. For `shared`, see `log_out`."""
    client = client or read_client_file(folder)
    tokens = ask_user(client, SCOPE, open_browser, send, cancelled)
    if tokens.scope.split() != [SCOPE]:
        if not shared:
            revoke(send, tokens.access_token)
        raise SignInError(
            "Google did not grant exactly 'read your email'. Sign in again and allow that box"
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
    return account_address(tokens.access_token, send)  # shows whether the Gmail API is switched on


def account_address(token: str, send: Send = send) -> str:
    """Of the mailbox that `token` can read."""
    answer = get_json(send, token, "profile", {"fields": "emailAddress"})
    try:
        return _Profile.model_validate_json(answer).emailAddress
    except ValidationError:
        raise GmailAnswerUnreadableError from None


def ask_user(
    client: DesktopClient | SignIn,
    scope: str,
    open_browser: Callable[[str], object],
    send: Send,
    cancelled: threading.Event | None = None,
    account: str = "",
) -> Tokens:
    """Google's page for one permission. The caller must check which one was granted. `account` is the address that
    the page suggests."""
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32)
    with Loopback(state) as loopback:
        open_browser(_consent_url(client, scope, loopback.url, verifier, state, account))
        code = loopback.wait(cancelled)
    return _request_tokens(
        send,
        {
            "grant_type": "authorization_code",
            "client_id": client.client_id,
            "client_secret": client.client_secret,
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": loopback.url,
        },
    )


def log_out(store: SignInStore, send: Send = send, *, shared: bool = False) -> bool:
    """Forget the sign-in here and at Google. Returns False if Google was not told. If the calendar or
    sending is connected too (`shared`), it is not: Google ends all permissions of an app together."""
    sign_in = store.load()
    store.delete()
    if sign_in is None:
        return True
    return not shared and revoke(send, sign_in.refresh_token)


def log_in_apart(
    folder: Path,
    store: SignInStore,
    others: Sequence[SignInStore],
    scope: str,
    not_granted: str,
    open_browser: Callable[[str], object],
    send: Send,
    *,
    client: DesktopClient | None = None,
    cancelled: threading.Event | None = None,
    account: str = "",
) -> None:
    """Sign in for one permission, next to `others` at Google that must keep theirs. Without a `client`, that of the last
    sign-in or of another one is used, as its file may be deleted by now, or else the file in `folder`."""
    saved = [sign_in for other in others if (sign_in := other.load())]
    access = client or store.load() or next(iter(saved), None) or read_client_file(folder)
    tokens = ask_user(access, scope, open_browser, send, cancelled, account)
    if tokens.scope.split() != [scope]:
        if not saved:  # see `log_out_apart`
            revoke(send, tokens.access_token)
        raise SignInError(not_granted)
    if not tokens.refresh_token:
        raise GmailAnswerUnreadableError
    store.save(
        SignIn(
            client_id=access.client_id,
            client_secret=access.client_secret,
            refresh_token=tokens.refresh_token,
        )
    )


def log_out_apart(store: SignInStore, others: Sequence[SignInStore], send: Send) -> bool:
    """Forget the sign-in here, and at Google too if none of `others` is connected: Google ends all permissions of an app
    together. Returns False if Google was not told."""
    sign_in = store.load()
    store.delete()
    if sign_in is None:
        return True
    return not any(other.load() for other in others) and revoke(send, sign_in.refresh_token)


def revoke(send: Send, token: str) -> bool:
    """End the access at Google. Returns False if that is not certain."""
    try:
        post_form(send, REVOKE_URL, {"token": token})
    except GmailRefusedError as error:
        return error.reason == "invalid_token"  # it had ended already
    except InboxError:
        return False
    return True


def has_client_file(folder: Path) -> bool:
    return len(list(folder.glob("client_secret*.json"))) == 1


def read_client_file(folder: Path) -> DesktopClient:
    files = list(folder.glob("client_secret*.json"))
    if len(files) != 1:
        raise SignInError(
            f"Expected one client_secret*.json file in {folder}, found {len(files)}."
            " See docs/gmail-setup.md"
        )
    try:
        return read_client(files[0].read_bytes())
    except OSError:
        raise SignInError("The client_secret file cannot be read") from None


def read_client(content: str | bytes) -> DesktopClient:
    """From the text of the file that Google offers for download."""
    try:
        return _ClientFile.model_validate_json(content).installed
    except ValidationError:
        raise SignInError(
            "The client_secret file is not the one of a 'Desktop app' client. See docs/gmail-setup.md"
        ) from None


def _consent_url(
    client: DesktopClient | SignIn,
    scope: str,
    redirect: str,
    verifier: str,
    state: str,
    account: str,
) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": client.client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": scope,
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",  # else Google may leave out the refresh token the second time
        **({"login_hint": account} if account else {}),
    }
    return f"{_CONSENT_URL}?{urlencode(query)}"


def _request_tokens(send: Send, fields: Mapping[str, str]) -> Tokens:
    answer = post_form(send, TOKEN_URL, fields)
    try:
        return Tokens.model_validate_json(answer)
    except ValidationError:
        raise GmailAnswerUnreadableError from None


class Loopback:
    """A web server on this computer only, for the one request that brings the browser back."""

    def __init__(self, state: str, port: int = 0) -> None:
        """Port 0 is any free one. Slack only comes back to a port that it knows."""
        self._answers: Queue[str | None] = Queue()
        self._server = _Server(("127.0.0.1", port), _handler(state, self._answers))
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self) -> Loopback:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def wait(self, cancelled: threading.Event | None = None) -> str:
        deadline = time.monotonic() + _WAIT_FOR_USER_S
        while time.monotonic() < deadline:
            if cancelled and cancelled.is_set():
                raise SignInError("The sign-in was cancelled")
            try:
                code = self._answers.get(timeout=0.5)  # short, else Windows ignores Ctrl+C
            except Empty:
                continue
            if code is None:
                raise SignInError("The sign-in was cancelled")
            return code
        raise SignInError("Nobody signed in within 5 minutes")


class _Server(ThreadingHTTPServer):  # threads, because browsers open connections they do not use
    daemon_threads = True
    # On Windows it would let another program take the same port. Elsewhere a second sign-in needs it.
    allow_reuse_address = sys.platform != "win32"


def _handler(state: str, answers: Queue[str | None]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            if not secrets.compare_digest(query.get("state", [""])[0].encode(), state.encode()):
                self.send_error(404)  # a favicon, or another program that guesses
                return
            code = query.get("code", [None])[0]
            page = b"Signed in. You can close this tab."
            if code is None:
                page = b"The sign-in was cancelled. You can close this tab."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            answers.put(code)

        def log_message(self, format: str, *args: object) -> None:
            """The default prints the address, which holds the code."""

    return Handler
