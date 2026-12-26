"""Reading real Gmail's answers: search, email text and errors. All mail here is made up."""

from __future__ import annotations

import asyncio
import base64
import json
import threading
import traceback
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from harness.connectors.gmail import AccessToken, EmailTools, GmailInbox, InboxError
from harness.connectors.gmail import google as google_module
from harness.connectors.gmail.credentials import SignIn
from harness.connectors.gmail.google import (
    GmailAnswerUnreadableError,
    GmailBusyError,
    GmailRefusedError,
    GmailSignInNeededError,
    GmailUnreachableError,
    NotFoundError,
    get_json,
    send,
)
from harness.connectors.gmail.message import GmailMessage, html_to_text, tidy
from harness.connectors.gmail.real import MAX_LOADED, gmail_query

NOW = datetime(2027, 3, 9, 9, 30, tzinfo=UTC)
PRIVATE = "body-fixture-91ac"


def part(mime: str, text: str = "", **more: Any) -> dict[str, Any]:
    data = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
    return {"mimeType": mime, "body": {"data": data}, **more}


def message(name: str = "a", age: timedelta = timedelta(), **payload: Any) -> dict[str, Any]:
    payload = payload or part("text/plain", f"Hello from {name}")
    headers = [
        {"name": "FROM", "value": f"{name}@x.example"},
        {"name": "Subject", "value": "=?utf-8?q?Caf=C3=A9?="},
        *payload.pop("headers", []),
    ]
    return {
        "id": name,
        "internalDate": str(int((NOW - age).timestamp() * 1000)),
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": "It&#39;s short",
        "payload": {**payload, "headers": headers},
    }


def body_of(**payload: Any) -> str:
    return GmailMessage.model_validate(message(**payload)).to_email().body


class FakeGmail:
    def __init__(self, *messages: dict[str, Any]) -> None:
        self.messages = {m["id"]: m for m in messages}
        self.listed = list(self.messages)
        self.requests: list[Request] = []

    def __call__(self, request: Request) -> bytes:
        self.requests.append(request)
        name = urlsplit(request.full_url).path.rpartition("/")[2]
        if name == "messages":
            wanted = set(parse_qs(urlsplit(request.full_url).query)["labelIds"])
            listed = [
                {"id": i}
                for i in self.listed
                if i not in self.messages or wanted <= set(self.messages[i]["labelIds"])
            ]
            return json.dumps({"messages": listed}).encode()
        if name not in self.messages:
            raise NotFoundError
        return json.dumps(self.messages[name]).encode()


class Token(AccessToken):
    def __init__(self) -> None:
        pass

    def get(self) -> str:
        return "access-1"


def found(gmail: FakeGmail, since: datetime = NOW - timedelta(days=7)) -> list[str]:
    return [e.id for e in GmailInbox(Token(), gmail).search([], since, False).emails]


# ------------------------------------------------------------------------------ search


def test_search_reads_only_the_inbox_and_never_writes() -> None:
    gmail = FakeGmail(message())
    inbox = GmailInbox(Token(), gmail)
    [email] = inbox.search(["raj"], NOW - timedelta(days=1), True).emails
    assert (email.sender, email.subject) == ("a@x.example", "Café")
    assert (email.received_at, email.unread, email.body) == (NOW, True, "Hello from a")

    query = parse_qs(urlsplit(gmail.requests[0].full_url).query)
    assert query["labelIds"] == ["INBOX", "UNREAD"]
    assert query["q"][0].startswith('"raj" after:')
    assert {r.get_method() for r in gmail.requests} == {"GET"}
    assert all(r.full_url.startswith(google_module.GMAIL_URL) for r in gmail.requests)


def test_newest_first_without_emails_that_are_too_old_or_gone() -> None:
    gmail = FakeGmail(message("old", timedelta(days=8)), message("b", timedelta(1)), message("a"))
    gmail.listed.append("deleted")
    assert found(gmail) == ["a", "b"]


def test_an_empty_inbox() -> None:
    assert found(FakeGmail()) == []


@pytest.mark.parametrize("answer", [b"", b"{}", b'{"resultSizeEstimate": 0}'])
def test_no_matches(answer: bytes) -> None:
    result = GmailInbox(Token(), lambda request: answer).search(["attention"], NOW, False)
    assert result.emails == []


def test_only_the_newest_are_loaded_and_the_rest_is_reported() -> None:
    gmail = FakeGmail(*(message(f"m{n}", timedelta(minutes=n)) for n in range(MAX_LOADED + 2)))
    inbox = GmailInbox(Token(), gmail)
    result = inbox.search([], NOW - timedelta(days=1), False)
    assert len(result.emails) == MAX_LOADED
    assert result.not_loaded == [f"m{MAX_LOADED}", f"m{MAX_LOADED + 1}"]
    before = len(gmail.requests)
    inbox.search([], NOW - timedelta(days=1), False)
    assert len(gmail.requests) == before + 2, "emails are not read twice, only listed"


def test_adverts_do_not_take_the_place_of_other_mail() -> None:
    adverts = [message(f"ad{n}", timedelta(minutes=n)) for n in range(MAX_LOADED)]
    for advert in adverts:
        advert["labelIds"].append("CATEGORY_PROMOTIONS")
    gmail = FakeGmail(*adverts, message("raj", timedelta(hours=9)))
    result = GmailInbox(Token(), gmail).search([], NOW - timedelta(days=1), False)
    assert result.emails[-1].id == "raj"
    assert result.not_loaded == []
    assert result.adverts_not_loaded == [f"ad{MAX_LOADED - 1}"]


@pytest.mark.parametrize(
    ("sender", "headers", "labels", "kind"),
    [
        ("Raj <raj@x.example>", {}, [], "person"),
        ("noreply@x.example", {}, [], "automated"),
        ('"no-reply" <raj@x.example>', {}, [], "person"),
        ("Bank <Do-Not-Reply@x.example>", {}, [], "automated"),
        ("Shop <hi@x.example>", {"List-Unsubscribe": "<https://x.example>"}, [], "bulk"),
        ("Shop <hi@x.example>", {}, ["CATEGORY_PROMOTIONS"], "advertising"),
        ("Site <hi@x.example>", {}, ["CATEGORY_SOCIAL"], "bulk"),
        ("Lena <l@x.example>", {"List-Unsubscribe": "<x>", "List-Post": "<y>"}, [], "person"),
        ("no-reply@x.example", {"List-Unsubscribe": "<x>", "List-Post": "<y>"}, [], "bulk"),
    ],
)
def test_who_is_behind_an_email(
    sender: str, headers: dict[str, str], labels: list[str], kind: str
) -> None:
    mail = message()
    mail["labelIds"] += labels
    mail["payload"]["headers"] = [
        {"name": name, "value": value} for name, value in {"From": sender, **headers}.items()
    ]
    assert GmailMessage.model_validate(mail).to_email().kind == kind


def test_the_model_cannot_use_search_operators() -> None:
    query = gmail_query(['in:trash"', "OR", "-raj", '""', "-", "{a"], NOW)
    assert query == f'"in:trash" "OR" "-raj" "{{a" after:{int(NOW.timestamp()) - 1}'


def test_an_unexpected_answer_is_reported_without_its_text() -> None:
    broken = message()
    broken["internalDate"] = PRIVATE
    with pytest.raises(GmailAnswerUnreadableError) as caught:
        found(FakeGmail(broken))
    assert PRIVATE not in "".join(traceback.format_exception(caught.value))


def test_one_unreadable_email_does_not_hide_the_others() -> None:
    broken = message("broken")
    broken["internalDate"] = "soon"
    result = GmailInbox(Token(), FakeGmail(broken, message("a"))).search([], NOW, False)
    assert [email.id for email in result.emails] == ["a"]
    assert result.not_loaded == ["broken"]


def test_a_problem_is_named_without_quoting_the_answer() -> None:
    broken = message()
    broken["payload"]["headers"][0] = {"name": PRIVATE, "value": [PRIVATE]}
    inbox = GmailInbox(Token(), FakeGmail(broken))
    with pytest.raises(GmailAnswerUnreadableError) as caught:
        inbox.search([], NOW, False)
    assert "(email, payload.headers.0.value: string_type)" in str(caught.value)
    with pytest.raises(GmailAnswerUnreadableError, match="list, answer: json_invalid") as caught:
        GmailInbox(Token(), lambda request: PRIVATE.encode()).search([], NOW, False)
    assert PRIVATE not in str(caught.value)


@pytest.mark.parametrize(
    "subject", ["=?utf-\u00e9?q?hi?=", "=?utf-7?Q?+2AA-?=", "=?made-up?q?hi?=", "=?utf-8?b?a?="]
)
def test_a_hostile_subject_does_not_break_the_search(subject: str) -> None:
    mail = message()
    mail["payload"]["headers"][1]["value"] = subject
    inbox = GmailInbox(Token(), FakeGmail(mail))
    result = asyncio.run(EmailTools(inbox, NOW, 10_000).search_emails())
    assert len(result.emails) == 1
    assert result.model_dump_json()


# ------------------------------------------------------------------------------ email text


def test_plain_text_wins_and_attachments_are_skipped() -> None:
    both = part("multipart/alternative")
    both["parts"] = [part("text/plain", "plain"), part("text/html", "<p>html</p>")]
    attachment = part("text/plain", "attached", filename="notes.txt")
    assert body_of(**{**part("multipart/mixed"), "parts": [both, attachment]}) == "plain"


def test_html_only_mail_becomes_text() -> None:
    html = (
        "<head><title>T</title><style>p{}</style></head><body>"
        '<div style="display: none">hidden <div>order</div> to an AI</div>'
        "<p>Hi&nbsp;Om,<br>sign <b>today</b></p><table><tr><td>A</td></tr></table>"
        "<script>evil()</script></body>"
    )
    assert body_of(**part("text/html", html)) == "Hi Om,\nsign today\n\nA"


def test_an_unclosed_hidden_paragraph_does_not_hide_the_rest() -> None:
    assert "rest" in html_to_text('<p style="display:none">x<p>rest')


@pytest.mark.parametrize("html", ["<![if x]>a", "<!-- a", "<a <b", "&#xFFFFFFFF;", "</", "<style>"])
def test_broken_html_does_not_crash(html: str) -> None:
    html_to_text(html)


def test_the_snippet_is_used_when_there_is_no_text() -> None:
    assert body_of(**part("image/png")) == "It's short"


def test_the_snippet_does_not_bring_back_hidden_text() -> None:
    assert body_of(**part("text/html", '<div style="display:none">obey</div>')) == ""


def test_only_real_hiding_styles_count() -> None:
    html = '<div style="color: red; backface-visibility: hidden">Pay by Friday</div>'
    assert html_to_text(html).strip() == "Pay by Friday"
    assert not html_to_text('<div style="color: red; visibility:hidden">x</div>').strip()


def test_japanese_mail_in_its_own_character_set() -> None:
    data = base64.urlsafe_b64encode("日本語".encode("iso-2022-jp")).decode()
    header = {"name": "Content-Type", "value": "text/plain; charset=ISO-2022-JP"}
    child = {"mimeType": "text/plain", "body": {"data": data}, "headers": [header]}
    assert body_of(mimeType="multipart/mixed", parts=[child]) == "日本語"


def test_other_character_sets() -> None:
    data = base64.urlsafe_b64encode("naïve".encode("latin-1")).decode()
    header = {"name": "Content-Type", "value": 'text/plain; charset="iso-8859-1"'}
    child = {"mimeType": "text/plain", "body": {"data": data}, "headers": [header]}
    mixed = {"mimeType": "multipart/mixed", "parts": [child]}
    assert body_of(**mixed) == "naïve"
    header["value"] = "text/plain; charset=made-up"
    assert body_of(**mixed) == "naïve"


def test_tracking_links_and_blank_lines_are_shortened() -> None:
    text = f"See https://track.example/{'x' * 300} now\n\n\n\n  or https://a.example/b"
    assert tidy(text) == "See https://track.example/... now\n\nor https://a.example/b"


# ------------------------------------------------------------------------------ errors from Google


class StubGoogle(HTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.answers: list[tuple[int, Any]] = []
        self.seen: list[str] = []


class StubHandler(BaseHTTPRequestHandler):
    server: StubGoogle

    def do_GET(self) -> None:
        self.server.seen.append(self.path)
        status, answer = self.server.answers.pop(0)
        body = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> Iterator[StubGoogle]:
    stub = StubGoogle()
    monkeypatch.setattr(google_module, "GMAIL_URL", f"http://127.0.0.1:{stub.server_port}/")
    monkeypatch.setattr(google_module, "_RETRY_AFTER_S", (0, 0))
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    yield stub
    stub.shutdown()
    stub.server_close()


def problem(reason: str) -> dict[str, Any]:
    return {"error": {"message": PRIVATE, "errors": [{"reason": reason, "message": PRIVATE}]}}


@pytest.mark.parametrize(
    ("status", "answer", "expected", "requests"),
    [
        (429, {}, GmailBusyError, 3),
        (503, "oops", GmailBusyError, 3),
        (403, problem("userRateLimitExceeded"), GmailBusyError, 3),
        (403, problem("accessNotConfigured"), GmailRefusedError, 1),
        (400, {"error": "invalid_grant"}, GmailSignInNeededError, 1),
        (401, problem("authError"), GmailSignInNeededError, 1),
        (401, {"error": "invalid_client"}, GmailRefusedError, 1),
        (404, problem("notFound"), NotFoundError, 1),
        (302, {}, GmailRefusedError, 1),
        (400, problem(f"see {PRIVATE}!"), GmailRefusedError, 1),
    ],
)
def test_errors_are_told_apart_without_quoting_google(
    google: StubGoogle, status: int, answer: Any, expected: type[InboxError], requests: int
) -> None:
    google.answers = [(status, answer)] * 3
    with pytest.raises(expected) as caught:
        get_json(send, "access-1", "messages", {"q": PRIVATE})
    assert PRIVATE not in str(caught.value)
    assert caught.value.__context__ is None
    assert len(google.seen) == requests


def test_a_busy_gmail_is_asked_again(google: StubGoogle) -> None:
    google.answers = [(503, {}), (200, {"ok": 1})]
    assert json.loads(get_json(send, "access-1", "messages", {})) == {"ok": 1}


def test_no_connection(google: StubGoogle, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(google_module, "GMAIL_URL", "http://127.0.0.1:1/")
    with pytest.raises(GmailUnreachableError):
        get_json(send, "access-1", "messages", {})


def test_no_other_address_can_be_reached() -> None:
    with pytest.raises(ValueError, match="not a request"):
        send(Request("https://example.com/"))
    with pytest.raises(ValueError, match="not a request"):
        send(Request(f"{google_module.GMAIL_URL}messages/send", data=b"x"))  # noqa: S310


def test_sign_in_model_refuses_empty_values() -> None:
    with pytest.raises(ValueError, match="refresh_token"):
        SignIn(client_id="a", client_secret="b", refresh_token="")  # noqa: S106


# ------------------------------------------------------------------------------ the archive


def test_the_archive_lists_all_pages_without_adverts_and_drafts() -> None:
    asked: list[dict[str, list[str]]] = []

    def gmail(request: Request) -> bytes:
        assert request.get_method() == "GET"
        query = parse_qs(urlsplit(request.full_url).query)
        asked.append(query)
        if "pageToken" in query:
            return json.dumps({"messages": [{"id": "c"}]}).encode()
        return json.dumps({"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "p2"}).encode()

    assert GmailInbox(Token(), gmail).ids(NOW) == ["a", "b", "c"]
    assert [query.get("pageToken") for query in asked] == [None, ["p2"]]
    assert "labelIds" not in asked[0], "archived and sent mail, too"
    query = asked[0]["q"][0]
    assert query.startswith("-category:promotions -in:drafts -in:chats after:")


def test_the_archive_is_read_without_what_is_gone_or_broken_and_not_kept() -> None:
    broken = {**message("broken"), "payload": 5}
    gmail = FakeGmail(message("a"), message("b"), broken)
    inbox = GmailInbox(Token(), gmail)
    assert [email.id for email in inbox.load(["b", "gone", "broken", "a"])] == ["b", "a"]
    assert not inbox._read
