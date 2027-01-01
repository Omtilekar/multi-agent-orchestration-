"""Sending an approved reply, with a made-up Google."""

from __future__ import annotations

import ast
import base64
import inspect
import json
import re
import ssl
from datetime import UTC, datetime
from email import message_from_bytes, policy
from http.client import RemoteDisconnected
from io import BytesIO
from pathlib import Path
from socket import gaierror
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest
from pydantic import ValidationError
from test_gmail_auth import Browser, FakeGoogle, MemoryStore, write_client

from harness.connectors.gmail import google as gmail_google
from harness.connectors.gmail.auth import AccessToken
from harness.connectors.gmail.credentials import SignIn
from harness.connectors.gmail.message import GmailMessage, only_address
from harness.connectors.outbox import GmailOutbox, OutboxError, answer, log_in, log_out
from harness.connectors.outbox import google as outbox_google
from harness.connectors.outbox.auth import SCOPE
from harness.connectors.outbox.google import (
    SEND_URL,
    MaybeSentError,
    OutboxSignInNeededError,
    send,
)
from harness.core.rights import RIGHTS
from harness.schemas import Email, NewReply

SRC = Path(gmail_google.__file__).parents[2]
SAVED = SignIn(client_id="id-1", client_secret="hush", refresh_token="refresh-1")  # noqa: S106
LONG_ID = f"<{'a' * 120}@mail.example>"
EMAIL = Email(
    id="m1",
    sender="Sofia Marin <sofia@acme.example>",
    subject="Vendor contract",
    received_at=datetime(2027, 1, 6, tzinfo=UTC),
    unread=True,
    body="Can you sign?",
    answer_to="sofia@acme.example",
    thread_id="t1",
    message_ids=("<first@acme.example>", LONG_ID),
)
PRIVATE = "Yes, Thursday. Grüße, Om"


def reply(text: str = PRIVATE, **changes: Any) -> NewReply:
    made = answer(EMAIL.model_copy(update=changes), text)
    assert made
    return made


class Google:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: Request) -> bytes:
        if request.full_url.startswith("https://oauth2"):
            return json.dumps({"access_token": "access-1", "expires_in": 3600}).encode()
        assert request.full_url == SEND_URL and request.get_method() == "POST"
        assert request.get_header("Authorization") == "Bearer access-1"
        assert isinstance(request.data, bytes)
        self.sent.append(json.loads(request.data))
        return b"{}"


def outbox(google: Any, store: MemoryStore | None = None) -> GmailOutbox:
    return GmailOutbox(AccessToken(store or MemoryStore(SAVED), google), google)


def test_a_reply_goes_to_the_sender_in_the_same_conversation() -> None:
    google = Google()
    outbox(google).send(reply(f"{PRIVATE}\n\nBest,\nOm", subject="Verträge für März " * 9))
    [sent] = google.sent
    assert sent["threadId"] == "t1"
    raw = base64.urlsafe_b64decode(sent["raw"])
    message = message_from_bytes(raw, policy=policy.default)
    assert message["To"] == "sofia@acme.example"
    assert message["Cc"] is None and message["Bcc"] is None and message["From"] is None
    assert message["Subject"] == f"Re: {('Verträge für März ' * 9).strip()}"
    assert message["In-Reply-To"].strip() == LONG_ID
    assert LONG_ID.encode() in raw, "not encoded, or other programs do not find the conversation"
    assert message["References"].split() == ["<first@acme.example>", LONG_ID]
    content = message.get_content().replace("\r\n", "\n").strip()  # type: ignore[attr-defined]
    assert content == f"{PRIVATE}\n\nBest,\nOm"
    assert all(line.endswith(b"\r\n") for line in raw.splitlines(keepends=True)[:-1])


def test_what_the_user_could_not_see_is_not_sent() -> None:
    assert reply("a\u202eb\u200b\x07c\u00a0d\r\n\te ").text == "abc d\n\te"
    assert reply("می\u200cروم").text == "می\u200cروم", "some scripts need it"
    assert answer(EMAIL, " \n\u200b ") is None
    assert reply(subject="RE: Hi").subject == "RE: Hi"
    assert reply(subject="Hi\r\nBcc: evil@x.example").subject == "Re: Hi Bcc: evil@x.example"
    assert reply(subject="").subject == "Re:"


@pytest.mark.parametrize(
    "field",
    [
        {"to": "a@x.example, b@x.example"},
        {"to": "a@x.example\nBcc: b@x.example"},
        {"to": "sofi\u0430@acme.example"},  # a Cyrillic letter
        {"to": "nobody"},
        {"subject": "Hi\nBcc: b@x.example"},
        {"text": ""},
    ],
)
def test_a_reply_that_is_more_than_it_seems_cannot_be_made(field: dict[str, str]) -> None:
    given = {"email_id": "m1", "to": "a@x.example", "subject": "Hi", "text": "Yes"}
    with pytest.raises(ValidationError) as caught:
        NewReply(**{**given, **field})  # type: ignore[arg-type]
    assert "x.example" not in str(caught.value)


@pytest.mark.parametrize(
    ("header", "address"),
    [
        ("Sofia <sofia@acme.example>", "sofia@acme.example"),
        ("sofia@acme.example", "sofia@acme.example"),
        ('"boss@real.example" <evil@x.example>', "evil@x.example"),
        ('"Marin, Sofia" <sofia@acme.example>', "sofia@acme.example"),
        ("a@x.example, b@x.example", ""),
        ("No reply <no-reply@shop.example>", ""),
        ("Team: a@x.example, b@x.example;", ""),
        ("", ""),
    ],
)
def test_only_one_plain_address_gets_an_answer(header: str, address: str) -> None:
    assert only_address(header) == address


def gmail_message(**headers: str) -> Email:
    listed = [{"name": name.replace("_", "-"), "value": value} for name, value in headers.items()]
    message = {"id": "m1", "threadId": "t1", "internalDate": "1", "payload": {"headers": listed}}
    return GmailMessage.model_validate(message).to_email()


def test_the_connector_finds_out_where_an_answer_goes() -> None:
    email = gmail_message(
        From="=?utf-8?q?ceo=40real.example=3E=2C_=3C?= <evil@x.example>",
        Message_ID="<two@x.example>",
        References="<one@x.example>\r\n <bad id> evil",
    )
    assert email.answer_to == "evil@x.example", "a name is not decoded into an address"
    assert email.thread_id == "t1"
    assert email.message_ids == ("<one@x.example>", "<two@x.example>")
    other = gmail_message(From="Sofia <sofia@acme.example>", Reply_To="desk@acme.example")
    assert other.answer_to == "desk@acme.example" and other.message_ids == ()


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", SEND_URL),
        ("POST", SEND_URL.removesuffix("/send")),
        ("POST", f"{SEND_URL}?uploadType=media"),
        ("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/m1/trash"),
        ("POST", "https://gmail.googleapis.com/gmail/v1/users/me/drafts/send"),
        ("DELETE", "https://gmail.googleapis.com/gmail/v1/users/me/messages/m1"),
        ("POST", "https://evil.example/"),
    ],
)
def test_nothing_but_a_message_can_be_sent(
    method: str, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("transmit", "transmit_once"):
        monkeypatch.setattr(outbox_google, name, lambda request: pytest.fail("it was sent"))
    with pytest.raises(ValueError, match="not a request"):
        send(Request(url, method=method))  # noqa: S310


class Opener:
    """Stands in for urllib: signing in works, sending ends in `failure`."""

    def __init__(self, failure: Exception) -> None:
        self.failure = failure
        self.tries = 0

    def open(self, request: Request, timeout: float) -> BytesIO:
        if request.full_url.startswith("https://oauth2"):
            return BytesIO(json.dumps({"access_token": "a", "expires_in": 3600}).encode())
        self.tries += 1
        raise self.failure


def refused(code: int, reason: str = "") -> HTTPError:
    body = json.dumps({"error": {"errors": [{"reason": reason}], "message": PRIVATE}}).encode()
    return HTTPError(SEND_URL, code, PRIVATE, None, BytesIO(body))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("failure", "expected", "words"),
    [
        (URLError(gaierror()), OutboxError, "Not sent: cannot reach Google"),
        (URLError(ConnectionRefusedError()), OutboxError, "Not sent: cannot reach Google"),
        (URLError(ssl.SSLCertVerificationError()), OutboxError, "Not sent: cannot reach"),
        (refused(429, "rateLimitExceeded"), OutboxError, "Not sent: Gmail is busy"),
        (refused(401, "authError"), OutboxSignInNeededError, "Not sent: the sign-in"),
        (refused(404, "notFound"), OutboxError, "Not sent: .* same account"),
        (refused(403, "insufficientPermissions"), OutboxError, "Not sent: Google refused"),
        (refused(503), MaybeSentError, "Nobody can say for certain"),
        (TimeoutError(), MaybeSentError, "Look under Sent"),
        (URLError(ConnectionResetError()), MaybeSentError, "Look under Sent"),
        (RemoteDisconnected(), MaybeSentError, "Look under Sent"),
    ],
)
def test_a_failure_says_whether_it_was_sent_and_is_never_tried_again(
    failure: Exception,
    expected: type[OutboxError],
    words: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opener = Opener(failure)
    monkeypatch.setattr(gmail_google, "_opener", opener)
    with pytest.raises(expected, match=words) as caught:
        outbox(send).send(reply())
    assert opener.tries == 1
    error: BaseException | None = caught.value
    while error:  # a traceback would show all of them
        assert PRIVATE not in str(error) and not isinstance(error, HTTPError)
        error = error.__context__


def test_without_a_sign_in_or_a_conversation_nothing_is_sent() -> None:
    google = Google()
    with pytest.raises(OutboxSignInNeededError):
        outbox(google, MemoryStore()).send(reply())
    with pytest.raises(OutboxError, match="conversation"):
        outbox(google).send(reply(thread_id=""))
    assert not google.sent


def test_login_asks_only_for_sending(tmp_path: Path) -> None:
    write_client(tmp_path, "installed")
    store, google, browser = MemoryStore(), FakeGoogle(scope=SCOPE), Browser(code="code-1")
    log_in(tmp_path, store, [MemoryStore()], browser, google, account="om@home.example")
    assert store.saved == SAVED
    assert browser.asked["scope"] == "https://www.googleapis.com/auth/gmail.send"
    assert browser.asked["login_hint"] == "om@home.example"


@pytest.mark.parametrize("scope", ["", f"{SCOPE} https://mail.google.com/"])
def test_any_other_permission_is_not_saved(tmp_path: Path, scope: str) -> None:
    store, google = MemoryStore(), FakeGoogle(scope=scope)
    with pytest.raises(OutboxError, match="did not grant"):
        log_in(tmp_path, store, [MemoryStore(SAVED)], Browser(code="code-1"), google)
    assert store.saved is None
    assert len(google.forms) == 1, "ending it at Google would end reading too"


def test_logout_tells_google_only_if_nothing_else_is_connected() -> None:
    store, google = MemoryStore(SAVED), FakeGoogle()
    assert not log_out(store, [MemoryStore(), MemoryStore(SAVED)], google)
    assert store.saved is None and google.forms == []
    store.saved = SAVED
    assert log_out(store, [MemoryStore()], google) and google.forms == [{"token": "refresh-1"}]


def test_no_reply_shows_in_a_repr() -> None:
    assert "sofia" not in repr(reply()).lower() and "Thursday" not in repr(reply())


def test_no_agent_can_send() -> None:
    """Guards against a mistake: only the page behind the click of the user may know the outbox."""
    may = {"api/home/desk.py", "api/home/accounts.py", "cli.py"}
    users, senders = set[str](), set[str]()
    for path in SRC.rglob("*.py"):
        name, source = path.relative_to(SRC).as_posix(), path.read_text(encoding="utf-8")
        if name.startswith("connectors/outbox/"):
            continue
        if re.search(r"connectors[. ](import[^\n]*)?outbox\b", source):
            users.add(name)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Attribute) and ast.unparse(node) == "outbox.send":
                senders.add(name)
    assert users == may
    assert senders == {"api/home/desk.py"}
    assert not any("send" in tool for rights in RIGHTS.values() for tool in rights.tools)


def test_only_the_approval_hands_out_a_reply_to_send() -> None:
    from harness.api.home.desk import Desk

    source = inspect.getsource(Desk.send_reply)
    assert source.index("_approvals.approve") < source.index("outbox.send")
    callers = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if re.search(r"\.send_reply\(", path.read_text(encoding="utf-8"))
    ]
    assert callers == ["api/home/app.py"]
