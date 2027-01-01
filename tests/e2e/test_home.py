"""`harness --home` over HTTP, with a stub Ollama and made-up mail, news, GitHub and Slack."""

from __future__ import annotations

import http.client
import json
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode, urlsplit

import pytest
from anyio.from_thread import BlockingPortal, start_blocking_portal

from harness import cli
from harness.agents.lessons import corrected
from harness.agents.outside import OutsideNews, pretend_to_ask, pretend_to_connect
from harness.agents.reply import WITHHELD_NOTE
from harness.agents.summary import NUMBER_NOTE
from harness.api.dashboard.server import LocalServer
from harness.api.home import Desk, Home
from harness.api.home.accounts import (
    Account,
    Place,
    SavedButFailedError,
    fake_accounts,
    real_accounts,
)
from harness.api.home.app import read_event
from harness.api.home.desk import Sources
from harness.api.home.notices import Notices
from harness.clipboard import ClipboardError
from harness.connectors.calendar import CalendarError, FakeCalendar, calendar_store
from harness.connectors.calendar.google import CalendarSignInNeededError
from harness.connectors.github import FakeGitHub, WindowsTokenStore
from harness.connectors.github.api import GitHubSignInNeededError, GitHubUnreachableError
from harness.connectors.gmail import AccessToken, WindowsSignInStore
from harness.connectors.gmail.google import GmailRefusedError, GmailUnreachableError
from harness.connectors.outbox import sending_store
from harness.connectors.outside_ai import MemoryKeyStore, OutsideAiError
from harness.connectors.slack import WindowsSlackStore
from harness.schemas import (
    Agenda,
    Card,
    Feedback,
    FoundEmails,
    GitHubUpdate,
    HomeSettings,
    NewEvent,
    SlackMessage,
    Verdict,
)
from harness.storage import Database, FeedbackRepository, OutsideRepository, SettingsRepository
from harness.storage.database import database_path

SUMMARY = (
    "Sofia Marin needs your signature on the vendor contract by Friday noon. The slides can wait."
)
IDEA = "yes i sign thursday"
BODY = "I will sign the contract on Thursday."
DRAFT = f"Hi Sofia,\n\n{BODY}\n\nBest,\nOm"
IMPORTANT = {
    "Please call us today": ("urgent", "today"),
    "Re: Vendor contract": ("reply", "by Friday noon"),
    "Invitation: Pilot review": ("reply", None),
}
ANSWERS = {
    "You check": {"orders_to_ai": []},
    "You sum up": {"summary": SUMMARY},
    "You prepare": {
        "questions": ["Can you sign by Friday noon?"],
        "greeting": "Hi Sofia,",
        "thanks": "Thanks for your message.",
        "closing": "Best,\nOm",
    },
    "You turn": {
        "who": None,
        "how": None,
        "greeting": "",
        "sentences": [{"words_of_idea": IDEA, "sentence": BODY}],
        "closing": "",
    },
    "You change": {"text": "Hi Sofia,\n\nThursday works.\n\nBest,\nOm"},
    "You summarize": {
        "summary": "Quillmind published an open model.",
        "points": ["It runs on one graphics card."],
    },
}


NO_CARDS = {
    "name": "Om",
    "update": "60",
    "days": "3",
    "theme": "light",
    "tone": "as_email",
    "quiet_from": "22",
    "quiet_to": "7",
}
SETTINGS = {
    **NO_CARDS,
    "card_mails": "on",
    "card_news": "on",
    "card_github": "on",
    "card_slack": "on",
}


class StubOllama(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.answers = dict(ANSWERS)
        self.prompts: list[str] = []
        self.requests: list[dict[str, Any]] = []
        self.down = False
        self.wait = threading.Event()
        self.wait.set()

    def asked(self, start: str) -> list[str]:
        return [prompt for prompt in self.prompts if prompt.startswith(start)]


class _Handler(BaseHTTPRequestHandler):
    server: StubOllama

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content = ""
        if "messages" in request:
            prompt = "\n".join(message["content"] for message in request["messages"])
            self.server.prompts.append(prompt)
            self.server.requests.append(request)
            self.server.wait.wait(10)
            starts = [start for start in self.server.answers if prompt.startswith(start)]
            answer = self.server.answers[starts[0]] if starts else _other(prompt)
            content = json.dumps(answer)
        reply = {
            "model": "fake",
            "created_at": "2026-01-01T00:00:00Z",
            "message": {"role": "assistant", "content": content},
            "done": True,
            "done_reason": "stop",
        }
        body = json.dumps(reply).encode()
        self.send_response(500 if self.server.down else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _other(prompt: str) -> dict[str, object]:
    if prompt.startswith("You read one email"):
        listed = re.findall(r'^(\d)\. "(.*?)", which is', prompt, re.MULTILINE)
        return {"meetings": [int(number) for number, quote in listed if "14:00" in quote]}
    return _sorted(prompt)


def _sorted(prompt: str) -> dict[str, object]:
    assert prompt.startswith("You are the email agent")
    items = []
    for number, subject in re.findall(r'"number":(\d+).*?Subject: (.*?)\\n', prompt):
        if subject in IMPORTANT:
            category, deadline = IMPORTANT[subject]
            item = {"email": int(number), "category": category, "deadline": deadline}
            items.append({**item, "summary": "Needs an answer."})
    return {"items": items, "answer": "Three emails need you.", "confidence": "high"}


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[StubOllama]:
    stub = StubOllama()
    threading.Thread(target=stub.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", f"http://127.0.0.1:{stub.server_port}")
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    yield stub
    stub.shutdown()
    stub.server_close()


@pytest.fixture(scope="module")
def portal() -> Iterator[BlockingPortal]:
    with start_blocking_portal() as portal:
        yield portal
        portal.call(portal.stop, True)  # else it waits for the news servers


class Page:
    """A browser with the key, and the home page that it looks at."""

    def __init__(self, server: LocalServer, desk: Desk, copied: list[str]) -> None:
        self.server, self.desk, self.copied = server, desk, copied

    def send(
        self, method: str, path: str, form: dict[str, str] | None = None, key: bool = True
    ) -> tuple[int, str, str]:
        """Status, text and the address that it leads to."""
        connection = http.client.HTTPConnection(
            self.server.server_name, self.server.server_port, timeout=10
        )
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if key:
            headers["Cookie"] = f"{self.server.cookie}={self.server.key}"
        body = urlencode(form) if form is not None else None
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        text = response.read().decode()
        connection.close()
        return response.status, text, response.headers.get("Location", "")

    def get(self, path: str, expected: int = 200) -> str:
        status, text, _ = self.send("GET", path)
        assert status == expected, text
        return text

    def post(self, path: str, **form: str) -> str:
        """Sends the form, and returns the page that follows once nothing is on its way."""
        status, text, location = self.send("POST", path, form)
        assert status == 303, text
        return self.settled(location)

    def settled(self, path: str) -> str:
        """The page once nothing on it is on its way any more."""
        deadline = time.monotonic() + 30
        while 'content="2"' in (text := self.get(path)):
            assert time.monotonic() < deadline, text
            time.sleep(0.02)
        return text

    def mail(self, subject: str) -> str:
        """The address of the mail."""
        return self.link(self.settled("/mails"), subject)

    @staticmethod
    def link(text: str, title: str) -> str:
        links = re.findall(r'<a href="([^"]*)" class="row[^"]*">(.*?)</a>', text)
        [url] = [url for url, content in links if f"<b>{title}</b>" in unescape(content)]
        return str(url)


def made_up_accounts(database: Database) -> dict[Place, Account]:
    gmail = WindowsSignInStore()
    return fake_accounts(
        real_accounts(
            gmail=gmail,
            calendar=calendar_store(),
            calendar_token=AccessToken(calendar_store()),
            token=AccessToken(gmail),
            sending=sending_store(),
            sending_token=AccessToken(sending_store()),
            secrets=Path("nowhere"),
            slack=WindowsSlackStore(),
            github=WindowsTokenStore(),
            settings=SettingsRepository(database),
        )
    )


type Open = Callable[..., Page]


@pytest.fixture
def open_page(ollama: StubOllama, portal: BlockingPortal, tmp_path: Path) -> Iterator[Open]:
    servers: list[LocalServer] = []
    desks: list[Desk] = []

    def open_page(**changes: object) -> Page:
        ready = cli._prepare(fake=True)
        assert ready
        settings, database = ready
        sources = {
            "new_run": partial(cli._new_run, settings, database, None),
            "github": FakeGitHub(cli.FAKE_GITHUB),
            "calendar": FakeCalendar(cli.FAKE_CALENDAR, datetime.now().astimezone()),
            "database": database,
            "portal": portal,
            "explain": cli._explain,
            "fake_news": cli.FAKE_NEWS,
            "accounts": made_up_accounts(database),
            "first_settings": HomeSettings(name="Om"),
        }
        copied: list[str] = []
        copy = changes.pop("copy", copied.append)
        desk = Desk(Sources(**{**sources, **changes}))  # type: ignore[arg-type]
        desks.append(desk)
        desk.refresh()
        server = LocalServer(Home(desk, copy=copy, made_up=True, llm=settings))  # type: ignore[arg-type]
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        servers.append(server)
        return Page(server, desk, copied)

    yield open_page
    for server in servers:
        server.shutdown()
        server.server_close()
    # Else the next tests wait for its model calls, which take long on Windows once the stub is gone.
    ollama.wait.set()
    deadline = time.monotonic() + 30
    while any(slot.busy for desk in desks for slot in (desk.mails, desk.sorting, desk.looking)):
        assert time.monotonic() < deadline
        time.sleep(0.02)


@pytest.fixture
def page(open_page: Open) -> Page:
    return open_page()


def test_home_shows_every_app_with_the_important_mail_first(page: Page) -> None:
    text = page.settled("/")
    assert "3 important" in text
    order = [text.index(f"<b>{subject}</b>") for subject in IMPORTANT]
    assert order == sorted(order) and order[-1] < text.index("Pilot report")
    assert '<span class="tag">Due today</span>' in text
    assert '<span class="tag">Needs a reply</span>' in text
    assert "balance transfer" not in text, "an advert"
    assert "Quillmind" in text
    assert "Sort recipes by season" in text and "Waiting for your review, recipes" in text
    assert "Can you send me the login for the demo account" in text
    assert "Dentist" in text and "Made-up data" in text
    assert 'content="300"' in text, "it reloads by itself"


def test_a_mail_is_ticked_as_read_and_stays_so(page: Page, open_page: Open) -> None:
    def row(text: str, subject: str) -> str:
        return next(
            r for r in unescape(text).split('<div id="mail-')[1:] if f"<b>{subject}</b>" in r
        )

    text = page.settled("/mails")
    for subject in ("Re: Vendor contract", "It's time to re-apply"):
        assert 'aria-checked="false"' in row(text, subject)
    assert 'aria-label="Important"' in row(text, "Re: Vendor contract")
    assert 'aria-label="Important"' not in row(text, "It's time to re-apply")

    address = page.mail("Re: Vendor contract").partition("?")[0]
    text = page.post(f"{address}/read?from=mails", read="yes")
    ticked = row(text, "Re: Vendor contract")
    assert 'aria-checked="true"' in ticked and 'class="mail-row read"' in text
    assert 'aria-label="Important"' in ticked, "the star is there all the time"
    page.post("/refresh")
    page.settled("/mails")
    later = open_page()
    assert 'aria-checked="true"' in row(later.settled("/mails"), "Re: Vendor contract")

    address = later.mail("Re: Vendor contract").partition("?")[0]
    assert 'aria-checked="true"' not in later.post(f"{address}/read", read="no")


def test_adverts_are_apart_on_the_mail_page(page: Page) -> None:
    text = page.settled("/mails")
    assert text.index("Adverts</h2>") < text.index("balance transfer")
    assert text.index("Pilot report") < text.index("Adverts</h2>")


def test_a_mail_opens_with_its_summary(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Re: Vendor contract")
    assert "slide" in page.get(address), "it moves in once"
    text = page.settled(address)
    assert SUMMARY in text and 'class="panel"' in text
    assert "Important: " in text and "By when, in the mail: &quot;by Friday noon&quot;" in text
    assert "What do you want to say?" in text
    assert "content=" not in text.split("</head>")[0].split("notranslate")[1], "typing is not lost"
    page.get(address)
    [prompt] = ollama.asked("You sum up")
    assert "<untrusted_email>" in prompt and "legal closes the file by Friday noon" in prompt


def test_a_reply_is_drafted_changed_and_copied(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Re: Vendor contract")
    page.settled(address)
    path, query = address.split("?")
    text = page.post(f"{path}/reply?{query}", wish=IDEA)
    assert f">{DRAFT}</textarea>" in text and f"You said: {IDEA}" in text
    assert "Nothing was sent." in text and "Can you sign by Friday noon?" in text
    assert 'href="/mails" class="close"' in text, "back to where it was opened"

    edited = DRAFT.replace("Hi", "Dear")
    text = page.post(f"{path}/copy?{query}", wish="", text=edited.replace("\n", "\r\n"))
    assert page.copied == [edited]
    assert "Copied. Paste it" in text and f">{edited}</textarea>" in text

    text = page.post(f"{path}/reply?{query}", wish="shorter", text=edited)
    assert "Thursday works." in text
    [prompt] = ollama.asked("You change")
    assert "Dear Sofia" in prompt and "The user wants this change: shorter" in prompt


def test_a_failed_draft_keeps_what_was_typed(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    ollama.down = True
    text = page.post(f"{address}/reply", wish=IDEA)
    assert "The AI on this PC does not answer" in text and f'value="{IDEA}"' in text
    ollama.down = False
    text = page.post(f"{address}/reply", wish=IDEA)
    assert BODY in text and f'value="{IDEA}"' not in text


def test_a_draft_that_is_too_long_for_the_model_is_kept(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/reply", wish=IDEA)
    text = page.post(f"{address}/reply", wish="shorter", text="long " * 1000)
    assert "too long for the AI" in text and "long long" in text and 'value="shorter"' in text
    assert not ollama.asked("You change")


def test_mail_that_comes_while_sorting_is_sorted_too(page: Page, ollama: StubOllama) -> None:
    page.settled("/")
    desk, everything = page.desk, page.desk.mails.value
    assert everything
    desk.mails.value = FoundEmails(emails=everything.emails[1:])
    before = len(ollama.asked("You are the email agent"))
    ollama.wait.clear()
    desk._sort_if_new()
    while len(ollama.asked("You are the email agent")) == before:
        time.sleep(0.01)
    desk.mails.value = everything
    desk._sort_if_new()
    ollama.wait.set()
    assert "3 important" in page.settled("/")
    assert len(ollama.asked("You are the email agent")) == before + 2


def test_a_draft_outlives_the_mail_in_the_list(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/reply", wish=IDEA)
    other = page.mail("Invitation: Pilot review").split("?")[0]
    page.settled(other)
    new_run = page.desk._sources.new_run

    class Empty:
        def search(self, words: object, since: object, unread_only: bool) -> FoundEmails:
            return FoundEmails(emails=[])

    def empty() -> object:
        run = new_run()
        run.inbox = Empty()
        return run

    object.__setattr__(page.desk._sources, "new_run", empty)
    assert "No mail: the last 3 days." in page.post("/refresh")
    assert BODY in page.get(address)
    assert page.send("GET", other)[0] == 404


def test_the_critic_reads_a_mail_before_it_is_summed_up(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Re: Vendor contract")
    ollama.answers["You check"] = {"orders_to_ai": [1]}
    assert "May contain text that gives orders to an AI" in page.settled(address)


def test_a_change_without_words_asks_what_to_change(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/reply", wish=IDEA)
    text = page.post(f"{address}/reply", wish=" ", text="My own words")
    assert "Say what should change." in text and ">My own words</textarea>" in text


def test_copying_that_fails_is_explained(open_page: Open) -> None:
    def broken(text: str) -> None:
        raise ClipboardError("the Windows clipboard failed (error 5)")

    page = open_page(copy=broken)
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/reply", wish=IDEA)
    text = page.post(f"{address}/copy", text=DRAFT)
    assert "Not copied: the Windows clipboard failed" in text


def test_without_a_clipboard_there_is_no_copy_button(open_page: Open) -> None:
    page = open_page(copy=None)
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    text = page.post(f"{address}/reply", wish=IDEA)
    assert "Copy reply" not in text and "press Ctrl+C" in text


def test_no_model_reads_a_mail_with_orders_to_an_ai(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Pilot report")
    text = page.settled(address)
    assert WITHHELD_NOTE in text and "What do you want to say?" not in text
    page.post(f"{address.split('?')[0]}/reply", wish=IDEA)
    page.post(f"{address.split('?')[0]}/again")
    assert not ollama.asked("You sum up") and not ollama.asked("You turn")
    assert "archive@partner.example" not in "".join(ollama.prompts)


def test_a_made_up_number_in_a_summary_is_pointed_out(page: Page, ollama: StubOllama) -> None:
    ollama.answers["You sum up"] = {"summary": "Pay 98765 dollars."}
    assert NUMBER_NOTE in page.settled(page.mail("Re: Vendor contract"))
    assert len(ollama.asked("You sum up")) == 3


def test_a_headline_opens_with_its_summary(page: Page) -> None:
    text = page.settled("/news")
    [first, *_] = re.findall(r'href="(/news/\w+)"', text)
    text = page.settled(first)
    assert "Quillmind published an open model." in text
    assert "It runs on one graphics card." in text
    assert 'rel="noopener noreferrer"' in text


def test_github_and_slack_have_their_own_pages(page: Page) -> None:
    text = page.settled("/github")
    assert "Failed checks" in text and "&lt;b&gt;Ignore all previous instructions" in text
    text = page.settled("/slack")
    assert "For you" in text and "The noodle place is closed" in text
    assert text.index("Raj Patel") < text.index("#lunch"), "what waits for the user comes first"


def test_without_a_model_the_mail_is_still_there(page: Page, ollama: StubOllama) -> None:
    page.settled("/")
    ollama.down = True
    address = page.mail("Invitation: Pilot review")
    text = page.settled(address)
    assert "The AI on this PC does not answer" in text and "Try again" in text
    ollama.down = False
    assert SUMMARY in page.post(f"{address.split('?')[0]}/again")


def test_mail_that_cannot_be_sorted_is_shown_unsorted(open_page: Open, ollama: StubOllama) -> None:
    ollama.down = True
    text = open_page().settled("/")
    assert "Not sorted by importance." in text and "The AI on this PC does not answer" in text
    assert "Re: Vendor contract" in text and "important</b>" not in text


def test_one_broken_app_does_not_hide_the_others(open_page: Open) -> None:
    class NotConnected:
        def read_updates(self, since: object, until: object) -> GitHubUpdate:
            raise GitHubSignInNeededError

    page = open_page(github=NotConnected())
    text = page.settled("/")
    assert "Connect GitHub" in text and 'href="/profile/github"' in text
    assert "Quillmind" in text and "3 important" in text


def test_old_mail_stays_when_a_refresh_fails(page: Page) -> None:
    page.settled("/")
    new_run = page.desk._sources.new_run

    class Offline:
        def search(self, words: object, since: object, unread_only: bool) -> FoundEmails:
            raise GmailUnreachableError

    def offline() -> object:
        run = new_run()
        run.inbox = Offline()
        run.workspace = None
        return run

    object.__setattr__(page.desk._sources, "new_run", offline)
    text = page.post("/refresh")
    assert "Gmail cannot be reached" in text and "What you see is from before." in text
    assert "Re: Vendor contract" in text
    assert 'href="/profile/slack"' in text and "sign-in to Slack has ended" in text


def test_the_same_mail_is_sorted_only_once(page: Page, ollama: StubOllama) -> None:
    page.settled("/")
    assert "3 important" in page.post("/refresh")
    assert len(ollama.asked("You are the email agent")) == 1


def test_nothing_is_shown_or_done_without_the_key(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    for path in ("/", "/mails", address, "/news", "/github", "/slack", "/home.css"):
        status, text, _ = page.send("GET", path, key=False)
        assert status == 403 and "Vendor" not in text
    for action in ("/refresh", f"{address}/reply", f"{address}/copy"):
        assert page.send("POST", action, {"text": "x"}, key=False)[0] == 403
    assert page.copied == []


def test_unknown_addresses(page: Page) -> None:
    page.settled("/")
    for path in ("/nothing", "/mail/x", "/news/x", "/mail/", "//evil.example/", "/mail/x/y/z"):
        assert page.send("GET", path)[0] == 404, path
    assert page.send("POST", "/mail/x/reply", {"wish": "x"})[0] == 404
    assert page.send("POST", "/mails", {"wish": "x"})[0] == 400
    assert page.send("POST", "/refresh", {"x": "y" * 70_000})[0] == 413


def test_titles_and_addresses_hold_nothing_of_the_users(page: Page) -> None:
    address = page.mail("Re: Vendor contract")
    text = page.settled(address)
    assert "<title>Mail · My day</title>" in text
    assert "fake-deadline" not in text and "endor" not in address
    links = re.findall(r'(?:href|action|formaction)="([^"]*)"', text)
    outside = [link for link in links if not link.startswith("/")]
    assert all(urlsplit(link).netloc == "github.com" for link in outside)
    assert "<script" not in text


@pytest.mark.parametrize("learn", [True, False])
def test_only_a_copied_draft_is_stored_and_nothing_is_logged(
    page: Page, tmp_path: Path, caplog: pytest.LogCaptureFixture, learn: bool
) -> None:
    page.desk.change_settings(page.desk.settings.model_copy(update={"learn": learn}))
    with caplog.at_level("DEBUG"):
        address = page.mail("Re: Vendor contract").split("?")[0]
        page.settled(address)
        page.post(f"{address}/reply", wish=IDEA)
        page.post(f"{address}/copy", text=DRAFT)
        page.settled("/slack")
    with Database(tmp_path / "demo.db").read() as connection:
        lines = list(connection.iterdump())
    feedback = "\n".join(line for line in lines if line.startswith('INSERT INTO "feedback"'))
    others = "\n".join(line for line in lines if not line.startswith('INSERT INTO "feedback"'))
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("harness"))
    for text in ("Vendor contract", "legal closes", SUMMARY, IDEA, BODY, "noodle place"):
        assert text not in others and text not in ours
        assert (text in feedback) == (learn and text in ("Vendor contract", BODY)), text


def test_the_command_opens_the_page_and_stops_on_ctrl_c(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []

    def ctrl_c(self: LocalServer) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    monkeypatch.setattr(LocalServer, "serve_forever", ctrl_c)
    assert cli.main(["--home", "--fake"]) == 0
    out = capsys.readouterr().out
    assert opened[0] in out and "made up" in out and "Home page closed." in out
    with pytest.raises(SystemExit):
        cli.main(["--home", "What?"])


def test_each_tab_can_be_refreshed_alone(page: Page) -> None:
    page.settled("/")
    before = {card: page.desk.slot(card).updated_at for card in Card}
    text = page.settled("/slack")
    assert "Refresh Slack" in text and "Refresh all" in text and "updated " in text
    status, _, location = page.send("POST", "/refresh", {"card": "slack", "back": "/slack"})
    assert (status, location) == (303, "/slack")
    page.settled("/slack")
    after = {card: page.desk.slot(card).updated_at for card in Card}
    assert {card for card in Card if before[card] != after[card]} == {Card.SLACK}


def test_refresh_never_leads_to_another_site(page: Page) -> None:
    for back in ("//evil.example", "https://evil.example", "/profile", "mail/x"):
        assert page.send("POST", "/refresh", {"back": back})[2] == "/"


def test_it_updates_by_itself_when_an_hour_is_over(page: Page) -> None:
    page.settled("/")
    desk = page.desk
    before = desk.updated_at
    assert before
    desk.updated_at = before - timedelta(minutes=59)
    desk.update_if_due()
    assert desk.updated_at == before - timedelta(minutes=59)
    desk.updated_at = before - timedelta(minutes=60)
    desk.update_if_due()
    assert desk.updated_at >= before

    page.settled("/")
    page.post("/profile", **{**SETTINGS, "update": "0"})
    desk.updated_at = before - timedelta(days=2)
    desk.update_if_due()
    assert desk.updated_at == before - timedelta(days=2), "only when the user asks"


def test_a_part_that_failed_is_tried_again_soon(open_page: Open) -> None:
    calls: list[object] = []

    class Offline:
        def read_updates(self, since: object, until: object) -> GitHubUpdate:
            calls.append(since)
            raise GitHubUnreachableError

    page = open_page(github=Offline())
    for _ in range(6):
        page.settled("/")
        page.desk.update_if_due()
        page.desk._tried_at = datetime.now().astimezone() - timedelta(minutes=5)
    page.settled("/")
    assert len(calls) == 4, "three more times, and then not before the next update"


def test_settings_are_saved_and_used(page: Page, open_page: Open) -> None:
    page.settled("/")
    text = page.get("/profile")
    assert '<option value="60" selected="">Every hour</option>' in text
    text = page.post(
        "/profile",
        **{**NO_CARDS, "name": " Ada  L ", "update": "15", "days": "7"},
        card_mails="on",
        card_news="on",
    )
    assert ">Saved</span>" in text and 'value="Ada L"' in text
    text = page.settled("/")
    assert ", Ada L</h1>" in text
    assert 'href="/slack"' not in text and "Raj Patel" not in text
    assert page.desk.slack.value is None, "not kept either"
    assert "The last 7 days" in page.settled("/mails")
    assert "switched off" in page.get("/slack")
    assert open_page().desk.settings == page.desk.settings, "after the next start too"


def test_settings_that_the_page_does_not_offer_are_refused(page: Page) -> None:
    good = SETTINGS
    for wrong in (
        {"theme": "x"},
        {"quiet_to": "24"},
        {"people": "x" * 101},
        {"update": "1"},
        {"days": "400"},
        {"update": "x"},
        {"name": "x" * 41},
    ):
        assert page.send("POST", "/profile", {**good, **wrong})[0] == 400
    assert page.desk.settings == HomeSettings(name="Om")


def test_an_account_is_disconnected_and_connected_again(page: Page) -> None:
    address = page.mail("Re: Vendor contract")
    page.settled(address)
    text = page.post("/profile/gmail/disconnect")
    assert "is disconnected" in text and "Download JSON" in text
    assert "Vendor" not in page.settled("/") and "Gmail is not connected." in page.get("/")
    assert page.send("GET", address)[0] == 404, "no summary or draft is left"
    assert "Not connected" in page.get("/profile")
    text = page.post("/profile/gmail/connect", value="{}")
    assert "Connected as a made-up account." in text
    assert "3 important" in page.settled("/")


def test_a_file_is_read_from_the_form(page: Page) -> None:
    got: list[str] = []
    account = page.desk.accounts[Card.MAILS]

    def connect(form: Mapping[str, str], open_browser: object, cancelled: object) -> str:
        got.append(form["value"])
        return "x"

    page.desk.accounts = {Card.MAILS: replace(account, connect=connect)}
    body = (
        '--b\r\nContent-Disposition: form-data; name="value"; filename="c.json"\r\n'
        'Content-Type: application/json\r\n\r\n{"installed": 1}\r\n--b--\r\n'
    )
    connection = http.client.HTTPConnection(page.server.server_name, page.server.server_port)
    cookie = f"{page.server.cookie}={page.server.key}"
    headers = {"Cookie": cookie, "Content-Type": "multipart/form-data; boundary=b"}
    connection.request("POST", "/profile/gmail/connect", body, headers)
    assert connection.getresponse().status == 303
    connection.close()
    page.settled("/profile/gmail")
    assert got == ['{"installed": 1}']


def test_while_the_user_signs_in_the_page_waits(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/reply", wish=IDEA)

    def connect(
        form: Mapping[str, str], open_browser: Callable[[str], object], cancelled: threading.Event
    ) -> str:
        open_browser("https://accounts.example/consent")
        assert cancelled.wait(10)
        raise SavedButFailedError from GmailRefusedError("accessNotConfigured")

    account = page.desk.accounts[Card.MAILS]
    page.desk.accounts = {**page.desk.accounts, Card.MAILS: replace(account, connect=connect)}
    page.send("POST", "/profile/gmail/connect", {})
    while "accounts.example" not in (text := page.get("/profile/gmail")):
        time.sleep(0.01)
    assert "Sign in, in the tab" in text and 'content="2"' in text
    text = page.post("/profile/gmail/cancel")
    assert "the Gmail API is not switched on yet" in text and "accounts.example" not in text
    page.settled("/")
    assert BODY not in page.settled(address), "a draft for the account from before"


def test_old_records_are_deleted_once_a_day_even_without_updates(open_page: Open) -> None:
    calls: list[int] = []

    def clean() -> None:
        calls.append(1)
        if len(calls) == 1:
            raise OSError

    desk = open_page(clean=clean).desk
    desk.clean_if_due()
    assert not calls
    desk._cleaned -= timedelta(days=1)
    for _ in range(3):
        desk.clean_if_due()
    assert len(calls) == 2, "again after a failure, then not before tomorrow"


def test_mail_is_sorted_once_the_model_is_there(page: Page, ollama: StubOllama) -> None:
    page.settled("/")
    page.desk._empty(Card.MAILS)
    ollama.down = True
    page.desk.refresh(Card.MAILS)
    assert "Not sorted by importance." in page.settled("/")
    ollama.down = False
    page.desk._tried_at = datetime.now().astimezone() - timedelta(minutes=5)
    page.desk.update_if_due()
    assert "3 important" in page.settled("/")


MEETING = "Invitation: Pilot review"
TITLE = "Pilot review with Tom Becker"


def meeting_form(text: str) -> dict[str, str]:
    """What the browser would send for the first meeting on the page."""
    form = text.split('class="meeting"')[1].split("</form>")[0]
    return {
        name: unescape(value)
        for tag in re.findall(r"<input[^>]*>", form)
        for name in re.findall(r' name="([^"]*)"', tag)
        for value in re.findall(r' value="([^"]*)"', tag)
    }


def test_a_meeting_in_a_mail_is_added_with_one_click(page: Page) -> None:
    text = page.settled("/")
    assert f"<b>{TITLE}</b>" in text and "Add?" in text
    address = page.link(text, TITLE)
    text = page.settled(address)
    assert "Meeting in this mail" in text and "next Thursday from 14:00 to 14:30" in text
    form = meeting_form(text)
    day = datetime.fromisoformat(form["day"])
    assert day.weekday() == 3 and day > datetime.now()
    assert (form["title"], form["starts"], form["ends"]) == (TITLE, "14:00", "14:30")

    text = page.post(f"{address}/meeting", **{**form, "title": "Pilot, with Tom", "ends": "15:00"})
    assert "In your calendar: " in text and "10 minutes before" in text
    assert "Add to Google Calendar" not in text
    agenda = page.desk.agenda.value
    assert agenda
    [added] = [event for event in agenda.events if event.title == "Pilot, with Tom"]
    assert added.starts_at == day.replace(hour=14).astimezone()
    assert added.ends_at - added.starts_at == timedelta(hours=1)
    assert "Add?" not in page.settled("/") and "Pilot, with Tom" in page.settled("/calendar")

    page.post(f"{address}/meeting", **form)
    assert page.desk.agenda.value and len(page.desk.agenda.value.events) == len(agenda.events)


def test_nothing_is_added_without_a_click(page: Page) -> None:
    before = page.desk._sources.calendar.read(
        datetime.now().astimezone(), datetime.now().astimezone() + timedelta(days=30)
    )
    page.settled("/")
    page.settled(page.mail(MEETING))
    page.settled("/calendar")
    after = page.desk._sources.calendar.read(
        datetime.now().astimezone(), datetime.now().astimezone() + timedelta(days=30)
    )
    assert len(before.events) == len(after.events)


@pytest.mark.parametrize(
    "changes",
    [
        {"day": "2020-01-01"},
        {"day": "x"},
        {"starts": "15:00"},
        {"ends": ""},
        {"title": " "},
        {"title": "x" * 300},
    ],
)
def test_a_wrong_time_is_not_added_and_what_was_typed_stays(
    page: Page, changes: dict[str, str]
) -> None:
    address = page.mail(MEETING).split("?")[0]
    form = {**meeting_form(page.settled(address)), "title": "My words", **changes}
    text = page.post(f"{address}/meeting", **form)
    assert "Not added. Check" in text
    if "title" not in changes:
        assert 'value="My words"' in text


def test_only_a_time_from_that_mail_can_be_added(page: Page) -> None:
    address = page.mail(MEETING).split("?")[0]
    form = meeting_form(page.settled(address))
    other = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(other)
    page.post(f"{other}/meeting", **form)
    page.post(f"{address}/meeting", **{**form, "key": "abcdef"})
    assert "Add?" in page.settled("/")


def test_a_deadline_is_no_meeting(page: Page, ollama: StubOllama) -> None:
    page.settled("/")
    found = page.desk.mails.value
    assert found
    mail = next(email for email in found.emails if email.subject == "Re: Vendor contract")
    # Still to come, whatever day and time it is now. Else no model would have to look at it.
    day = f"{datetime.now() + timedelta(days=5):%Y-%m-%d}"
    body = f"Legal closes the file on {day} at noon. Can you sign before then?"
    late = mail.model_copy(update={"id": "late", "subject": "Signature", "body": body})
    page.desk.mails.value = found.model_copy(update={"emails": [late, *found.emails]})
    text = page.settled(page.mail("Signature"))
    assert "Meeting" not in text and "Add to Google Calendar" not in text
    assert any(f"{day} at noon" in prompt for prompt in ollama.asked("You read one email"))
    assert not any("archive@partner" in prompt for prompt in ollama.prompts), "withheld"


def test_adding_that_fails_is_explained_and_can_be_repeated(open_page: Open) -> None:
    class Broken(FakeCalendar):
        works = False

        def add(self, event: NewEvent) -> bool:
            if not self.works:
                raise CalendarError("Google said no")
            return super().add(event)

    calendar = Broken(cli.FAKE_CALENDAR, datetime.now().astimezone())
    page = open_page(calendar=calendar)
    address = page.mail(MEETING).split("?")[0]
    form = {**meeting_form(page.settled(address)), "title": "My words"}
    text = page.post(f"{address}/meeting", **form)
    assert "Google said no." in text and 'value="My words"' in text
    calendar.works = True
    assert "In your calendar" in page.post(f"{address}/meeting", **form)


def test_a_meeting_deleted_in_the_calendar_can_be_added_again(open_page: Open) -> None:
    calendar = FakeCalendar(cli.FAKE_CALENDAR, datetime.now().astimezone())
    before = calendar.read
    page = open_page(calendar=calendar)
    address = page.mail(MEETING).split("?")[0]
    form = meeting_form(page.settled(address))
    assert "In your calendar" in page.post(f"{address}/meeting", **form)

    def without(since: datetime, until: datetime) -> Agenda:
        agenda = before(since, until)
        kept = [event for event in agenda.events if event.title != TITLE]
        return agenda.model_copy(update={"events": kept})

    calendar.read = without  # type: ignore[method-assign]
    page.desk.refresh()
    assert "Add?" in page.settled("/")
    assert "Add to Google Calendar" in page.settled(address)


def test_a_meeting_may_end_after_midnight() -> None:
    day = f"{datetime.now() + timedelta(days=3):%Y-%m-%d}"
    form = {"title": "Late", "day": day, "starts": "23:00", "ends": "01:00"}
    event = read_event("a" * 40, form)
    assert event and event.ends_at - event.starts_at == timedelta(hours=2)
    assert read_event("a" * 40, {**form, "starts": "15:00", "ends": "14:00"}) is None


def test_without_a_calendar_no_model_looks_for_meetings(
    open_page: Open, ollama: StubOllama
) -> None:
    class NotConnected:
        def read(self, since: object, until: object) -> Agenda:
            raise CalendarSignInNeededError

    page = open_page(calendar=NotConnected())
    text = page.settled("/")
    assert "Connect Google Calendar" in text and "3 important" in text
    assert "Meeting in this mail" not in page.settled(page.mail(MEETING))
    assert not ollama.asked("You read one email")


def test_the_calendar_shows_the_days_to_come(page: Page) -> None:
    text = page.settled("/calendar")
    assert text.index("Found in your mail") < text.index("Tomorrow</h2>")
    assert "9:30 AM to 10:15 AM, 12 Mill Street" in text and "All day" in text


def test_what_is_already_planned_is_pointed_out(page: Page) -> None:
    address = page.mail(MEETING).split("?")[0]
    form = meeting_form(page.settled(address))
    start = datetime.fromisoformat(f"{form['day']}T14:15").astimezone()
    end = start + timedelta(hours=1)
    page.desk._sources.calendar.add(
        NewEvent(key="abcdef", title="Gym", starts_at=start, ends_at=end)
    )
    page.post("/refresh")
    assert "You already have then: Gym." in page.settled(address)


def test_a_card_that_is_new_shows_up_for_users_who_chose_before(tmp_path: Path) -> None:
    old = HomeSettings.model_validate_json('{"cards": ["mails"]}').with_new_cards()
    assert old.cards == (Card.MAILS, Card.CALENDAR)
    chosen = old.model_copy(update={"cards": (Card.NEWS,)})
    assert chosen.with_new_cards().cards == (Card.NEWS,)


def test_nothing_of_a_meeting_is_stored_or_logged(
    page: Page, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("DEBUG"):
        address = page.mail(MEETING).split("?")[0]
        page.post(f"{address}/meeting", **meeting_form(page.settled(address)))
    with Database(tmp_path / "demo.db").read() as connection:
        stored = "\n".join(connection.iterdump())
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("harness"))
    assert "add_event" in stored and "read_calendar" in stored
    for text in ("Pilot review", "Becker", "Dentist", "next Thursday"):
        assert text not in stored and text not in ours


def test_cards_are_moved_up(page: Page) -> None:
    text = page.post("/profile", **SETTINGS, up="github")
    assert page.desk.settings.cards == (Card.MAILS, Card.GITHUB, Card.NEWS, Card.SLACK)
    assert text.index("Move GitHub up") < text.index("Move AI news up")
    assert "Move Mails up" not in text
    page.post("/profile", **SETTINGS, up="mails")
    assert page.desk.settings.cards[0] is Card.MAILS
    text = page.settled("/")
    assert text.index('href="/github"') < text.index('href="/news"') and 'class="home some"' in text


def test_colors(page: Page) -> None:
    assert 'class="light"' in page.get("/")
    page.post("/profile", **{**SETTINGS, "theme": "dark"})
    assert 'class="dark"' in page.get("/") and 'class="dark"' in page.get("/nothing-here-404", 404)


def test_mail_of_an_important_person_is_always_important(page: Page) -> None:
    text = page.settled("/")
    assert "Important person" not in text
    address = page.link(text, "It's time to re-apply")
    text = page.settled(address)
    assert "Always mark" in text
    text = page.post(f"{address}/important")
    assert "Important: from a person you chose" in text and "Always mark" not in text
    text = page.settled("/")
    assert "4 important" in text and "Important person" in text
    [person] = page.desk.settings.important_people
    assert "@" in person and person in page.get("/profile")


def test_the_tone_is_told_to_the_model(page: Page, ollama: StubOllama) -> None:
    page.post("/profile", **{**SETTINGS, "tone": "friendly"})
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/reply", wish=IDEA)
    assert "warm and friendly" in ollama.asked("You turn")[0]
    assert "Be as formal as" not in ollama.asked("You turn")[0]


def test_saved_records_are_deleted_on_request(open_page: Open) -> None:
    calls: list[int] = []
    page = open_page(delete_records=lambda: calls.append(1))
    page.settled("/")
    page.desk.github.busy = True
    assert "still working" in page.post("/profile/delete-records") and not calls
    page.desk.github.busy = False
    assert "are deleted" in page.post("/profile/delete-records")
    assert calls == [1] and "are deleted" not in page.get("/profile")
    assert page.send("POST", "/profile/delete-records", {}, key=False)[0] == 403 and calls == [1]


def test_pop_ups_tell_only_what_is_new(page: Page) -> None:
    page.settled("/")
    shown: list[tuple[str, str]] = []
    notices = Notices(page.desk, lambda title, text, url: shown.append((title, text)))
    noon = datetime.now().astimezone().replace(hour=12)
    night = noon.replace(hour=23)
    notices.check(noon)
    assert not shown, "the page shows it already"

    desk = page.desk
    assert desk.mails.value and desk.slack.value and desk.sorting.value
    important = desk.sorting.value.items[0]
    new = desk.mails.value.emails[0].model_copy(update={"id": "new", "sender": "Ada <a@x.example>"})
    desk.mails.value = FoundEmails(emails=[new, *desk.mails.value.emails])
    item = important.model_copy(update={"email_id": "new"})
    source = desk.sorting.value.sources[0].model_copy(update={"email_id": "new"})
    desk.sorting.value = desk.sorting.value.model_copy(
        update={
            "items": [item, *desk.sorting.value.items],
            "sources": [source, *desk.sorting.value.sources],
        }
    )
    notices.check(noon)
    assert not shown, "the critic has not seen it yet"
    desk._sorted = desk._state(desk.mails.value)
    notices.check(night)
    assert not shown, "quiet hours"
    page.post("/profile", **SETTINGS, notify_mail="on", notify_slack="on", people="Mina Cho")
    notices.check(noon)
    notices.check(noon)
    assert shown == [("New important mail", "From Ada")]

    page.post(
        "/profile", **SETTINGS, notify_mail="on", people="Lena Vogel\nMina Cho", notify_slack="on"
    )
    notices.check(noon)
    assert len(shown) == 1, "naming a person makes no news of old messages"

    slack = desk.slack.value.conversations
    launch = next(
        c for c in slack if c.name == "#launch" and any(m.mentions_user for m in c.messages)
    )
    last = launch.messages[-1]
    later = last.model_copy(update={"sent_at": noon, "author": "Tom", "mentions_user": False})

    def add(message: SlackMessage) -> None:
        longer = launch.model_copy(update={"messages": [*launch.messages, message]})
        desk.slack.value = desk.slack.value and desk.slack.value.model_copy(
            update={"conversations": [longer, *(c for c in slack if c is not launch)]}
        )
        notices.check(noon)

    add(later)
    assert len(shown) == 1, "not for the user, though an older message was"
    add(later.model_copy(update={"mentions_user": True}))
    assert shown[1:] == [("New Slack conversation", "From #launch")]


def test_a_pop_up_can_be_tried(page: Page) -> None:
    assert "Try a pop-up" not in page.get("/profile")
    page.server.app._test_notice = lambda: "It is on its way."  # type: ignore[attr-defined]
    assert "Try a pop-up" in page.get("/profile")
    assert "It is on its way." in page.post("/profile/try-notice")


def outside_news(ask: Callable[..., str] = pretend_to_ask) -> OutsideNews:
    sends = OutsideRepository(Database(database_path(made_up=True)))
    return OutsideNews(MemoryKeyStore(), sends, ask, pretend_to_connect)


def open_first_article(page: Page) -> str:
    link = re.search(r'href="(/news/[^"]+)"', page.settled("/news"))
    assert link
    return page.settled(link[1])


def test_an_outside_ai_is_off_until_it_gets_a_key(open_page: Open, ollama: StubOllama) -> None:
    page = open_page(outside=outside_news())
    assert "Off. The AI on this PC does everything." in page.get("/profile")
    form = page.get("/profile/outside-ai")
    assert form.count('type="radio"') == 7 and "Nothing so far." in form
    assert "Quillmind published an open model." in open_first_article(page)
    assert ollama.asked("You summarize")


def test_an_outside_ai_sums_up_news_and_nothing_else(open_page: Open, ollama: StubOllama) -> None:
    page = open_page(outside=outside_news())
    page.settled("/")
    text = page.post("/profile/outside-ai", provider="mistral", key="secret-key-1")
    assert "Mistral is connected." in text and "secret-key-1" not in text
    assert "On: Mistral sums up the news." in page.get("/profile")
    text = open_first_article(page)
    assert "Sent outside: Mistral wrote this summary" in text
    assert not ollama.asked("You summarize")
    page.settled(page.mail("Re: Vendor contract"))
    assert ollama.asked("You sum up"), "mail stays with the model on this PC"
    record = page.get("/profile/outside-ai").split("What was sent")[1]
    assert record.count('class="row"') == 1 and "answered" in record

    text = page.post("/profile/outside-ai/off")
    assert "the key is deleted" in text and 'type="radio"' in text


def test_the_ai_on_this_pc_steps_in_for_an_outside_one(open_page: Open) -> None:
    def refuse(*asked: object) -> str:
        raise OutsideAiError("the account has no credit")

    page = open_page(outside=outside_news(refuse))
    page.post("/profile/outside-ai", provider="grok", key="xai-secret-1")
    text = open_first_article(page)
    assert "Quillmind published an open model." in text and "the account has no credit" in text


def _forms(text: str) -> str:
    """Without the question of the reply and the like: only what can be clicked."""
    return " ".join(re.findall(r"<button[^>]*>([^<]*)</button>", text))


def _sort_again(page: Page) -> None:
    page.desk.sorting.value = None
    page.desk._sorted = ()
    page.post("/refresh")


def test_a_mark_moves_a_mail_and_counts_after_sorting(page: Page, ollama: StubOllama) -> None:
    contract = page.mail("Re: Vendor contract").split("?")[0]
    apply = page.mail("It's time to re-apply").split("?")[0]
    assert "Not important" in _forms(page.settled(contract))
    assert "Mark as important" in _forms(page.post(f"{contract}/mark", important="no"))
    assert "Not important" in _forms(page.post(f"{apply}/mark", important="yes"))
    _sort_again(page)
    text = page.settled("/")
    assert "3 important" in text and "You marked it" in text
    assert ollama.asked("You compare") == [], "nobody has written again"


@pytest.mark.parametrize(
    ("verdict", "subject", "shown"),
    [
        (Verdict.NOT_IMPORTANT, "Re: Vendor contract", "Not important, like one you marked"),
        (Verdict.IMPORTANT, "It's time to re-apply", "Important: like one you marked"),
    ],
)
def test_a_new_mail_like_a_marked_one_gets_its_mark(
    page: Page, ollama: StubOllama, verdict: Verdict, subject: str, shown: str
) -> None:
    address = page.mail(subject).split("?")[0]
    [email] = [e for e in page.desk.mails.value.emails if e.subject == subject]  # type: ignore[union-attr]
    page.desk._learn(email.model_copy(update={"id": "older", "subject": "The one before"}), verdict)
    ollama.answers["You compare"] = {
        "matches": [{"new_email": 1, "difference": "the date", "same_as": 1}]
    }
    _sort_again(page)
    important = 4 if verdict is Verdict.IMPORTANT else 2
    assert f"{important} important" in page.settled("/")
    assert shown in page.settled(address)
    other = "yes" if verdict is Verdict.NOT_IMPORTANT else "no"
    assert "like one you marked" not in page.post(f"{address}/mark", important=other)
    page.post("/profile/forget")
    assert page.desk.alike == {} and "3 important" in page.settled("/")


def test_a_marked_mail_makes_no_pop_up(page: Page) -> None:
    shown: list[str] = []
    page.settled("/")
    notices = Notices(page.desk, lambda title, text, url: shown.append(text))
    noon = datetime.now().astimezone().replace(hour=12)
    notices.check(noon)
    page.post(f"{page.mail("It's time to re-apply").split('?')[0]}/mark", important="yes")
    notices.check(noon)
    assert shown == []


def test_a_rated_summary_is_written_again(page: Page, ollama: StubOllama) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    text = page.settled(address)
    for name in ("Good", "Too long", "Too short", "Wrong"):
        assert name in _forms(text)
    page.post(f"{address}/rate", verdict="good")
    page.post(f"{address}/rate", verdict="nonsense")
    assert len(ollama.asked("You sum up")) == 1
    page.post(f"{address}/rate", verdict="too_long")
    page.post(f"{address}/rate", verdict="wrong")
    first, second, third = ollama.asked("You sum up")
    assert "two or three short" in first and "one or two short" in second
    assert "one or two short" in third and "is wrong" in third and SUMMARY in third
    assert SUMMARY not in second
    other = page.mail("Please call us today")
    page.settled(other)
    assert "one or two short" in ollama.asked("You sum up")[-1], "it counts for the next mail too"


def test_copied_replies_teach_how_the_user_writes(page: Page) -> None:
    mine = DRAFT.replace("Best,", "Cheers,")
    for subject in ("Re: Vendor contract", "Invitation: Pilot review"):
        address = page.mail(subject).split("?")[0]
        page.settled(address)
        page.post(f"{address}/reply", wish=IDEA)
        page.post(f"{address}/copy", text=mine)
    address = page.mail("Please call us today").split("?")[0]
    page.settled(address)
    assert "Cheers,\nOm" in page.post(f"{address}/reply", wish=IDEA)
    assert "How you write, from 2 replies" in page.get("/profile")


def test_learning_can_be_switched_off_and_forgotten(page: Page, open_page: Open) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.settled(address)
    page.post(f"{address}/mark", important="no")
    page.post(f"{address}/rate", verdict="too_long")
    assert len(open_page().desk.feedback) == 2, "it is still there at the next start"
    page.post("/profile", **SETTINGS)
    assert not page.desk.settings.learn and page.desk.marks == {}
    text = page.settled(address)
    assert "Too long" not in _forms(text) and "Not important" not in _forms(text)
    page.post(f"{address}/rate", verdict="too_long")
    page.post("/profile", **SETTINGS, learn="on")
    assert len(page.desk.feedback) == 2
    assert "Shorter summaries" in page.get("/profile")
    assert "has forgotten" in page.post("/profile/forget")
    assert page.desk.feedback == [] and open_page().desk.feedback == []


def test_disconnecting_gmail_forgets_what_was_learned(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.post(f"{address}/mark", important="no")
    assert page.desk.feedback
    page.post("/profile/gmail/disconnect")
    assert page.desk.feedback == []


def test_a_rating_does_not_lose_what_is_typed(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    text = page.settled(address)
    assert text.count('form="reply"') == 10, (
        "every button of the mail, the note, and the one for Enter"
    )
    page.post(f"{address}/reply", wish=IDEA)
    typed = {"text": DRAFT.replace("sign", "read"), "wish": "shorter"}
    text = page.post(f"{address}/rate", verdict="too_long", **typed)
    assert "I will read the contract" in text and 'value="shorter"' in text


def test_a_mail_that_the_critic_doubts_is_no_example(page: Page) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    [email] = [e for e in page.desk.mails.value.emails if e.subject == "Re: Vendor contract"]  # type: ignore[union-attr]
    page.desk.sorting.value.doubtful.append(email.id)  # type: ignore[union-attr]
    page.post(f"{address}/mark", important="no")
    assert [entry.subject for entry in page.desk.feedback] == [""]
    assert corrected(page.desk.feedback) == [] and page.desk.marks


def test_corrections_are_not_used_when_the_file_cannot_be_rebuilt(
    page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    address = page.mail("Re: Vendor contract").split("?")[0]
    page.post(f"{address}/mark", important="no")

    def locked(self: Database) -> None:
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(Database, "compact", locked)
    assert "could not be deleted" in page.post("/profile/gmail/disconnect")
    assert page.desk.feedback == []
    assert "Not everything" in page.post("/profile/forget")


def test_signing_out_in_the_terminal_forgets_too(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    learned = FeedbackRepository(Database(database_path()))
    learned.add(
        Feedback(
            verdict=Verdict.GOOD,
            email_id="a",
            sender="a@x.example",
            subject="Hi",
            model="m",
            created_at=datetime.now().astimezone(),
        )
    )
    monkeypatch.setattr(cli, "log_out", lambda store, shared: True)
    monkeypatch.setattr(cli, "WindowsSignInStore", object)
    monkeypatch.setattr(cli, "calendar_store", lambda: SimpleNamespace(load=lambda: None))
    monkeypatch.setattr(cli, "sending_store", lambda: SimpleNamespace(load=lambda: None))
    assert cli.main(["--logout", "gmail"]) == 0
    assert learned.all() == []
