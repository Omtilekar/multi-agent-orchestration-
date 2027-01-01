"""The Slack connector against a made-up Slack: signing in, reading, and what it may never do."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import Message
from typing import Any
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from harness.connectors.slack import SlackWorkspace, api, auth, client_id, log_in, log_out, real
from harness.connectors.slack.api import (
    READ_METHODS,
    SlackAnswerUnreadableError,
    SlackBusyError,
    SlackRefusedError,
    SlackSignInNeededError,
    SlackUnreachableError,
    send,
)
from harness.connectors.slack.auth import SCOPES, SlackSignIn, SlackSignInError
from harness.schemas import ConversationKind
from harness.storage.database import PROJECT_ROOT

NOW = datetime(2027, 3, 9, 14, 0, tzinfo=UTC)
SINCE = NOW - timedelta(days=2)
TOKEN = "xoxp-made-up"  # noqa: S105


def ts(hours_ago: float) -> str:
    return f"{(NOW - timedelta(hours=hours_ago)).timestamp():.6f}"


class MemoryStore:
    def __init__(self, sign_in: SlackSignIn | None = None) -> None:
        self.saved = sign_in

    def load(self) -> SlackSignIn | None:
        return self.saved

    def save(self, sign_in: SlackSignIn) -> None:
        self.saved = sign_in

    def delete(self) -> None:
        self.saved = None


class FakeSlack:
    """Answers by method, or by method and channel."""

    def __init__(self, **answers: Any) -> None:
        self.answers: dict[str, Any] = {
            "auth.test": {"user_id": "U0"},
            "users.conversations": {"channels": []},
            "conversations.history": {"messages": []},
            "auth.revoke": {"revoked": True},
        } | {name.replace("__", "."): answer for name, answer in answers.items()}
        self.calls: list[tuple[str, str, dict[str, str]]] = []
        self.tokens: set[str | None] = set()

    def __call__(self, request: Request) -> bytes:
        parts = urlsplit(request.full_url)
        method = parts.path.removeprefix("/api/")
        body = request.data.decode() if isinstance(request.data, bytes) else ""
        params = {name: values[0] for name, values in parse_qs(parts.query or body).items()}
        self.calls.append((request.get_method(), method, params))
        self.tokens.add(request.get_header("Authorization"))
        answer = self.answers[method]
        if callable(answer):
            answer = answer(params)
        return json.dumps({"ok": True, **answer}).encode()


# ------------------------------------------------------------------------------ signing in


class Browser:
    def __init__(self, **answer: str) -> None:
        self.answer = answer
        self.asked: dict[str, str] = {}

    def __call__(self, url: str) -> None:
        self.asked = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        answer = {"state": self.asked["state"], **self.answer}
        query = "&".join(f"{name}={value}" for name, value in answer.items())
        address = self.asked["redirect_uri"].replace("localhost", "127.0.0.1")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        threading.Thread(target=lambda: opener.open(f"{address}/?{query}").read()).start()


def tokens(scope: str = ",".join(SCOPES)) -> dict[str, Any]:
    return {
        "app_id": "A1",
        "authed_user": {"id": "U0", "scope": scope, "access_token": TOKEN, "token_type": "user"},
        "team": {"id": "T1", "name": "Acme"},
    }


def test_login_asks_only_to_read_and_keeps_the_token() -> None:
    slack, store, browser = FakeSlack(oauth__v2__access=tokens()), MemoryStore(), Browser(code="c1")
    assert log_in("1.2", store, browser, slack) == "Acme"
    assert store.saved == SlackSignIn(token=TOKEN)
    assert TOKEN not in repr(store.saved)
    assert "scope" not in browser.asked, "a bot would be added to the workspace"
    asked = browser.asked["user_scope"].split(",")
    assert all(scope.endswith((":read", ":history")) for scope in asked)
    [(http, _, form)] = slack.calls
    assert http == "POST"
    assert form["code"] == "c1" and form["redirect_uri"] == browser.asked["redirect_uri"]
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert challenge == browser.asked["code_challenge"]
    assert "client_secret" not in form


@pytest.mark.parametrize("scope", [",".join([*SCOPES, "chat:write"]), "users:read", ""])
def test_login_refuses_and_ends_any_other_permission(scope: str) -> None:
    slack, store = FakeSlack(oauth__v2__access=tokens(scope)), MemoryStore()
    with pytest.raises(SlackSignInError, match="exactly the reading permissions"):
        log_in("1.2", store, Browser(code="c1"), slack)
    assert store.saved is None
    assert [method for _, method, _ in slack.calls] == ["oauth.v2.access", "auth.revoke"]


def test_a_cancelled_login_saves_nothing() -> None:
    store = MemoryStore()
    with pytest.raises(SlackSignInError, match="cancelled"):
        log_in("1.2", store, Browser(error="access_denied"), FakeSlack())
    assert store.saved is None


def test_logout_always_deletes_the_local_sign_in() -> None:
    def unreachable(request: Request) -> bytes:
        raise SlackUnreachableError

    for sender, told in ((FakeSlack(), True), (unreachable, False)):
        store = MemoryStore(SlackSignIn(token=TOKEN))
        assert log_out(store, sender) is told
        assert store.saved is None
    assert log_out(MemoryStore(), unreachable), "there was nothing to end"


def test_the_client_id_is_needed_and_checked() -> None:
    assert client_id({auth.CLIENT_ID: " 123.456 "}) == "123.456"
    for wrong in ("", "xoxp-1-2"):
        with pytest.raises(SlackSignInError, match="slack-setup") as caught:
            client_id({auth.CLIENT_ID: wrong})
        assert not wrong or wrong not in str(caught.value)


def test_the_setup_steps_name_the_same_app_settings() -> None:
    text = (PROJECT_ROOT / "docs" / "slack-setup.md").read_text(encoding="utf-8")
    manifest = json.loads(text.split("```json")[1].split("```")[0])
    config = manifest["oauth_config"]
    assert config["redirect_urls"] == [auth.REDIRECT_URL]
    assert config["scopes"] == {"user": list(SCOPES)}
    assert config["pkce_enabled"] is True


# ------------------------------------------------------------------------------ requests


def test_only_methods_that_read_can_be_called() -> None:
    assert not {m for m in READ_METHODS if m.rsplit(".", 1)[1] not in _READING}
    for method, address in (
        ("POST", "chat.postMessage"),
        ("GET", "chat.postMessage"),
        ("GET", "auth.revoke"),
        ("POST", "conversations.history"),
        ("GET", "../evil"),
    ):
        with pytest.raises(ValueError, match="may send"):
            send(Request(f"{api.API_URL}{address}", method=method))  # noqa: S310
    with pytest.raises(ValueError, match="may send"):
        send(Request("https://slack.com.evil.example/api/auth.test"))


_READING = {"test", "history", "replies", "conversations", "info"}


class Opener:
    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.tried = 0

    def open(self, request: Request, timeout: float) -> Any:
        self.tried += 1
        raise self.errors.pop(0) if len(self.errors) > 1 else self.errors[0]


def http_error(code: int, **headers: str) -> urllib.error.HTTPError:
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return urllib.error.HTTPError("https://slack.com/private-81", code, "private-81", message, None)


@pytest.mark.parametrize(
    ("error", "expected", "waits"),
    [
        (http_error(429, Retry_After="7"), SlackBusyError, [7, 7]),
        (http_error(429, Retry_After="900"), SlackBusyError, []),
        (http_error(503), SlackBusyError, [1, 2]),
        (http_error(302), SlackRefusedError, []),
        (urllib.error.URLError("private-81"), SlackUnreachableError, []),
    ],
)
def test_failed_requests(
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected: type[Exception],
    waits: list[float],
) -> None:
    waited: list[float] = []
    monkeypatch.setattr(api, "_opener", Opener(error))
    monkeypatch.setattr(api.time, "sleep", waited.append)
    with pytest.raises(expected) as caught:
        send(Request(f"{api.API_URL}auth.test"))  # noqa: S310
    assert waited == waits
    assert "private-81" not in str(caught.value)
    assert caught.value.__context__ is None


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ('{"ok": false, "error": "token_revoked"}', SlackSignInNeededError),
        ('{"ok": false, "error": "ratelimited"}', SlackBusyError),
        ('{"ok": false, "error": "missing_scope"}', SlackRefusedError),
        ('{"ok": false, "error": "private text 81"}', SlackRefusedError),
        ('{"ok": true}', SlackAnswerUnreadableError),
        ("<html>private text 81", SlackAnswerUnreadableError),
    ],
)
def test_answers_that_are_no_answer(answer: str, expected: type[Exception]) -> None:
    with pytest.raises(expected) as caught:
        SlackWorkspace(TOKEN, lambda request: answer.encode()).read(SINCE)
    assert "81" not in str(caught.value)


# ------------------------------------------------------------------------------ reading


def person(params: dict[str, str]) -> dict[str, Any]:
    names = {"U0": "Om", "U1": "Raj Patel", "U2": "Lena Vogel"}
    return {"user": {"name": "x", "profile": {"display_name": names[params["user"]]}}}


def by_channel(**messages: list[dict[str, Any]]) -> Callable[[dict[str, str]], dict[str, Any]]:
    return lambda params: {"messages": messages.get(params["channel"], [])}


def test_reads_direct_messages_channels_and_threads() -> None:
    slack = FakeSlack(
        users__info=person,
        users__conversations={
            "channels": [
                {"id": "C1", "name": "launch", "is_channel": True},
                {"id": "C2", "name": "silent", "is_channel": True},
                {"id": "D1", "is_im": True, "user": "U1"},
            ]
        },
        conversations__history=by_channel(
            D1=[
                {"ts": ts(1), "user": "U0", "text": "Sure &amp; done"},
                {"ts": ts(2), "user": "U1", "text": "Can you look at <https://a.example/x|this>?"},
            ],
            C1=[
                {"ts": ts(3), "user": "U2", "subtype": "channel_join", "text": "joined"},
                {
                    "ts": ts(5),
                    "user": "U2",
                    "text": "<@U0> and <!here>: see <#C2|silent>",
                    "thread_ts": ts(5),
                    "reply_count": 1,
                    "latest_reply": ts(4),
                },
                {
                    "ts": ts(6),
                    "bot_id": "B1",
                    "username": "Builds",
                    "subtype": "bot_message",
                    "attachments": [{"fallback": "Build failed"}],
                },
            ],
        ),
        conversations__replies={
            "messages": [
                {"ts": ts(5), "user": "U2", "text": "<@U0> and <!here>: see <#C2|silent>"},
                {"ts": ts(4), "user": "U1", "text": "", "files": [{"id": "F1"}]},
            ]
        },
    )
    found = SlackWorkspace(TOKEN, slack).read(SINCE)
    assert found.not_read == 0
    direct, thread, channel = found.conversations
    assert (direct.name, direct.kind) == ("Raj Patel", ConversationKind.DIRECT)
    assert [m.text for m in direct.messages] == [
        "Can you look at this (https://a.example/x)?",
        "Sure & done",
    ]
    assert [m.from_user for m in direct.messages] == [False, True]
    assert (thread.name, thread.kind) == ("#launch", ConversationKind.THREAD)
    assert thread.messages[1].text == "[with a file]"
    assert [(m.author, m.text) for m in channel.messages] == [
        ("Builds", "Build failed"),
        ("Lena Vogel", "@Om and @here: see #silent"),
    ]
    assert channel.messages[1].mentions_user
    assert {http for http, _, _ in slack.calls} == {"GET"}
    assert slack.tokens == {f"Bearer {TOKEN}"}


def test_a_token_that_cannot_be_saved_is_ended() -> None:
    class Broken(MemoryStore):
        def save(self, sign_in: SlackSignIn) -> None:
            raise SlackSignInError("disk full")

    slack = FakeSlack(oauth__v2__access=tokens())
    with pytest.raises(SlackSignInError, match=r"disk full$"):
        log_in("1.2", Broken(), Browser(code="c1"), slack)
    assert slack.calls[-1][1] == "auth.revoke"
    assert slack.tokens == {None, f"Bearer {TOKEN}"}

    slack = FakeSlack(oauth__v2__access=tokens("chat:write"), auth__revoke={"ok": False})
    with pytest.raises(SlackSignInError, match="remove the app in Slack yourself"):
        log_in("1.2", MemoryStore(), Browser(code="c1"), slack)


def test_reads_once_per_time_span() -> None:
    slack = FakeSlack()
    workspace = SlackWorkspace(TOKEN, slack)
    workspace.read(SINCE)
    calls = len(slack.calls)
    workspace.read(SINCE)
    workspace.read(SINCE + timedelta(days=1))
    assert len(slack.calls) == calls


def test_what_is_too_much_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(real, "MAX_CONVERSATIONS", 2)
    channels = [{"id": f"C{n}", "name": f"c{n}"} for n in range(3)] + [
        {"id": "D1", "is_im": True, "user": "U1"}
    ]
    slack = FakeSlack(
        users__info=person,
        users__conversations={"channels": channels},
        conversations__history={
            "messages": [{"ts": ts(1), "user": "U1", "text": "Hi"}],
            "has_more": True,
        },
    )
    found = SlackWorkspace(TOKEN, slack).read(SINCE)
    assert {c.id for c in found.conversations} == {"D1", "C0"}, "direct messages come first"
    assert found.not_read == 2 + 2


def test_direct_messages_do_not_push_out_all_channels() -> None:
    people = [{"id": f"D{n}", "is_im": True, "user": "U1"} for n in range(50)]
    gone = {"id": "D99", "is_im": True, "user": "U9", "is_user_deleted": True}
    slack = FakeSlack(
        users__info=person,
        users__conversations={"channels": [*people, gone, {"id": "C1", "name": "launch"}]},
    )
    found = SlackWorkspace(TOKEN, slack).read(SINCE)
    read = {params["channel"] for _, method, params in slack.calls if "channel" in params}
    assert "C1" in read and "D99" not in read and len(read) == real.MAX_CONVERSATIONS
    assert found.not_read == 51 - real.MAX_CONVERSATIONS


def test_a_busy_slack_does_not_lose_what_was_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(real, "_PARALLEL", 1)
    busy = {"ok": False, "error": "ratelimited"}

    def history(params: dict[str, str]) -> dict[str, Any]:
        return (
            {"messages": [{"ts": ts(1), "user": "U1", "text": "Hi"}]}
            if (params["channel"] == "C0" and float(params["oldest"]) >= SINCE.timestamp())
            else busy
        )

    channels = {"channels": [{"id": f"C{n}", "name": f"c{n}"} for n in range(5)]}
    slack = FakeSlack(users__conversations=channels, conversations__history=history)
    workspace = SlackWorkspace(TOKEN, slack)
    found = workspace.read(SINCE)
    assert [c.id for c in found.conversations] == ["C0"]
    assert found.conversations[0].messages[0].author == "somebody"
    assert found.not_read == 4
    assert sum(m == "conversations.history" for _, m, _ in slack.calls) == 2, "stops asking"
    again = workspace.read(SINCE - timedelta(days=20))
    assert again.conversations == found.conversations and again.not_read == 5
    with pytest.raises(SlackBusyError):
        SlackWorkspace(TOKEN, slack).read(SINCE - timedelta(days=20))


def test_a_long_thread_keeps_its_first_and_newest_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(real, "MAX_MESSAGES", 2)
    start = {"ts": ts(9), "user": "U1", "text": "first", "reply_count": 4, "latest_reply": ts(1)}

    def replies(params: dict[str, str]) -> dict[str, Any]:
        if "cursor" not in params:
            older = [start, {"ts": ts(8), "user": "U1", "text": "old"}]
            return {
                "messages": older,
                "has_more": True,
                "response_metadata": {"next_cursor": "n"},
            }
        newer = [{"ts": ts(hour), "user": "U1", "text": f"{hour} h ago"} for hour in (2, 1)]
        return {"messages": newer}

    slack = FakeSlack(
        users__info=person,
        users__conversations={"channels": [{"id": "D1", "is_im": True, "user": "U1"}]},
        conversations__history={"messages": [start]},
        conversations__replies=replies,
    )
    thread = SlackWorkspace(TOKEN, slack).read(SINCE).conversations[0]
    assert thread.kind is ConversationKind.THREAD and thread.direct
    assert [m.text for m in thread.messages] == ["first", "2 h ago", "1 h ago"]


def test_a_channel_that_is_gone_does_not_hide_the_others() -> None:
    def history(params: dict[str, str]) -> dict[str, Any]:
        if params["channel"] == "C1":
            return {"ok": False, "error": "channel_not_found"}
        return {"messages": [{"ts": ts(1), "user": "U1", "text": "Hi"}]}

    slack = FakeSlack(
        users__info={"ok": False, "error": "user_not_found"},
        users__conversations={"channels": [{"id": "C1", "name": "a"}, {"id": "C2", "name": "b"}]},
        conversations__history=history,
    )
    [conversation] = SlackWorkspace(TOKEN, slack).read(SINCE).conversations
    assert conversation.id == "C2"
    assert conversation.messages[0].author == "somebody"


def test_reads_one_day_of_a_conversation_and_of_a_thread() -> None:
    first = {"ts": ts(30), "user": "U1", "text": "first"}
    slack = FakeSlack(
        users__info=person,
        users__conversations={"channels": [{"id": "C1", "name": "a"}]},
        conversations__history={"messages": [{"ts": ts(3), "user": "U0", "text": "Hi <@U2>"}]},
        conversations__replies={"messages": [first, {"ts": ts(2), "user": "U2", "text": "yes"}]},
    )
    workspace = SlackWorkspace(TOKEN, slack)
    start, end = NOW - timedelta(hours=4), NOW
    day = workspace.part("C1", start, end)
    thread = workspace.part(f"C1:{ts(30)}", start, end)
    assert day and [(m.author, m.text, m.from_user) for m in day.messages] == [
        ("Om", "Hi @Lena Vogel", True)
    ]
    assert thread and [m.text for m in thread.messages] == ["first", "yes"]
    assert thread.kind is ConversationKind.THREAD and thread.id == f"C1:{ts(30)}"
    reads = [params for _, method, params in slack.calls if method.endswith(("history", "replies"))]
    assert {(p["oldest"], p["latest"]) for p in reads} == {(ts(4), ts(0))}
    assert workspace.part("C9", start, end) is None, "not in it any more"
    assert sum(method == "users.conversations" for _, method, _ in slack.calls) == 1


def test_a_busy_slack_is_not_taken_for_a_deleted_day() -> None:
    slack = FakeSlack(
        users__conversations={"channels": [{"id": "C1", "name": "a"}]},
        conversations__history={"ok": False, "error": "ratelimited"},
    )
    with pytest.raises(SlackBusyError):
        SlackWorkspace(TOKEN, slack).part("C1", SINCE, NOW)
