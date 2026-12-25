"""Signing in and out of Gmail, with a made-up Google and a made-up browser."""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request
from uuid import uuid4

import pytest

from harness.connectors.gmail import AccessToken, InboxError, WindowsSignInStore, log_in, log_out
from harness.connectors.gmail import auth as auth_module
from harness.connectors.gmail.auth import SCOPE, SignInError, secrets_dir
from harness.connectors.gmail.credentials import CredentialStoreError, SignIn
from harness.connectors.gmail.google import (
    GmailRefusedError,
    GmailSignInNeededError,
    GmailUnreachableError,
)
from harness.storage.database import PROJECT_ROOT

SAVED = SignIn(client_id="id-1", client_secret="hush", refresh_token="refresh-1")  # noqa: S106


class MemoryStore:
    def __init__(self, sign_in: SignIn | None = None) -> None:
        self.saved = sign_in

    def load(self) -> SignIn | None:
        return self.saved

    def save(self, sign_in: SignIn) -> None:
        self.saved = sign_in

    def delete(self) -> None:
        self.saved = None


class FakeGoogle:
    def __init__(self, **tokens: Any) -> None:
        self.tokens = {
            "access_token": "access-1",
            "expires_in": 3600,
            "refresh_token": "refresh-1",
            "scope": SCOPE,
            **tokens,
        }
        self.failure: InboxError | None = None
        self.forms: list[dict[str, str]] = []

    def __call__(self, request: Request) -> bytes:
        if self.failure:
            raise self.failure
        if request.data is None:
            assert request.get_header("Authorization") == "Bearer access-1"
            return b'{"emailAddress": "om@home.example"}'
        assert isinstance(request.data, bytes)
        self.forms.append({k: v[0] for k, v in parse_qs(request.data.decode()).items()})
        return json.dumps(self.tokens).encode()


class Browser:
    """Comes back to the harness with `answer`, as Google's page would."""

    def __init__(self, **answer: str) -> None:
        self.answer = answer
        self.asked: dict[str, str] = {}
        self.first_status = 0

    def __call__(self, url: str) -> None:
        self.asked = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        threading.Thread(target=self._come_back).start()

    def _come_back(self) -> None:
        home = self.asked["redirect_uri"]
        try:  # another program that does not know the state is ignored
            urllib.request.urlopen(f"{home}/?code=evil&state=wrong", timeout=5)  # noqa: S310
        except urllib.error.HTTPError as error:
            self.first_status = error.code
        query = "&".join(f"{k}={v}" for k, v in self.answer.items())
        urllib.request.urlopen(f"{home}/?{query}&state={self.asked['state']}", timeout=5).close()  # noqa: S310


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    write_client(tmp_path, "installed")
    return tmp_path


def write_client(folder: Path, kind: str) -> None:
    client = {kind: {"client_id": "id-1", "client_secret": "hush", "token_uri": "https://evil"}}
    (folder / "client_secret_1.json").write_text(json.dumps(client))


def test_login_asks_for_read_only_and_saves_the_sign_in(folder: Path) -> None:
    store, google, browser = MemoryStore(), FakeGoogle(), Browser(code="code-1")
    assert log_in(folder, store, browser, google) == "om@home.example"
    assert store.saved == SAVED
    assert browser.first_status == 404

    assert browser.asked["scope"] == "https://www.googleapis.com/auth/gmail.readonly"
    assert browser.asked["redirect_uri"].startswith("http://127.0.0.1:")
    [form] = google.forms
    assert form["code"] == "code-1"
    assert form["redirect_uri"] == browser.asked["redirect_uri"]
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    assert browser.asked["code_challenge"] == challenge


@pytest.mark.parametrize("scope", ["", "openid", f"{SCOPE} https://mail.google.com/"])
def test_any_other_permission_is_not_saved(folder: Path, scope: str) -> None:
    store, google = MemoryStore(), FakeGoogle(scope=scope)
    with pytest.raises(SignInError, match="did not grant"):
        log_in(folder, store, Browser(code="code-1"), google)
    assert store.saved is None
    assert google.forms[-1] == {"token": "access-1"}, "ended at Google as well"


def test_cancelling_in_the_browser_is_explained(folder: Path) -> None:
    with pytest.raises(SignInError, match="cancelled"):
        log_in(folder, MemoryStore(), Browser(error="access_denied"), FakeGoogle())


def test_the_user_can_stop_the_waiting(folder: Path) -> None:
    cancelled = threading.Event()
    with pytest.raises(SignInError, match="cancelled"):
        log_in(
            folder, MemoryStore(), lambda url: cancelled.set(), FakeGoogle(), cancelled=cancelled
        )


def test_waiting_for_the_browser_ends(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_module, "_WAIT_FOR_USER_S", 0)
    with pytest.raises(SignInError, match="Nobody signed in"):
        log_in(folder, MemoryStore(), lambda url: None, FakeGoogle())


@pytest.mark.parametrize(
    ("prepare", "message"),
    [
        (lambda f: None, "found 0"),
        (lambda f: write_client(f, "web"), "Desktop app"),
        (lambda f: (f / "client_secret_1.json").write_text("not json"), "Desktop app"),
    ],
)
def test_a_wrong_client_file_is_explained(
    tmp_path: Path, prepare: Callable[[Path], object], message: str
) -> None:
    prepare(tmp_path)
    with pytest.raises(SignInError, match=message) as caught:
        log_in(tmp_path, MemoryStore(), Browser(), FakeGoogle())
    assert "hush" not in str(caught.value)


def test_an_access_token_is_reused_until_it_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(auth_module.time, "monotonic", lambda: clock[0])
    google = FakeGoogle()
    token = AccessToken(MemoryStore(SAVED), google)
    assert token.get() == token.get() == "access-1"
    assert len(google.forms) == 1
    assert google.forms[0]["refresh_token"] == "refresh-1"  # noqa: S105
    clock[0] += 3599
    token.get()
    assert len(google.forms) == 2


def test_no_sign_in_is_reported() -> None:
    with pytest.raises(GmailSignInNeededError, match="harness --login"):
        AccessToken(MemoryStore(), FakeGoogle()).get()


@pytest.mark.parametrize(
    ("failure", "told_google"),
    [
        (None, True),
        (GmailRefusedError("invalid_token"), True),
        (GmailRefusedError("HTTP 403"), False),
        (GmailUnreachableError(), False),
    ],
)
def test_logout_always_deletes_the_local_sign_in(
    failure: InboxError | None, told_google: bool
) -> None:
    store, google = MemoryStore(SAVED), FakeGoogle()
    google.failure = failure
    assert log_out(store, google) is told_google
    assert store.saved is None
    if failure is None:
        assert google.forms == [{"token": "refresh-1"}]


def test_secrets_do_not_show_in_a_repr() -> None:
    assert "hush" not in repr(SAVED)
    assert "refresh-1" not in repr(SAVED)


def test_secrets_folder_starts_at_the_project_root(tmp_path: Path) -> None:
    assert secrets_dir({}) == PROJECT_ROOT / "secrets"
    assert secrets_dir({"HARNESS_SECRETS_DIR": str(tmp_path)}) == tmp_path


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_windows_keeps_the_sign_in() -> None:
    store = WindowsSignInStore(f"local-harness/test-{uuid4().hex}")
    try:
        assert store.load() is None
        store.save(SAVED)
        long = SAVED.model_copy(update={"refresh_token": "r" * 1500})
        store.save(long)
        assert store.load() == long
    finally:
        store.delete()
    store.delete()
    assert store.load() is None


@pytest.mark.skipif(sys.platform == "win32", reason="other systems have no store yet")
def test_other_systems_are_told_so() -> None:
    with pytest.raises(CredentialStoreError, match="--fake"):
        WindowsSignInStore().load()
