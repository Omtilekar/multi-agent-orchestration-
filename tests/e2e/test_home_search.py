"""The Search page of `harness --home`, over HTTP with a stub Ollama and made-up mail."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence

import pytest
from test_home import Open, Page, StubOllama, ollama, open_page, portal

from harness import cli
from harness.agents.search import NOTHING_FITS
from harness.connectors.gmail import FakeInbox
from harness.memory.search import SearchIndex
from harness.schemas import Card
from harness.schemas.search import SearchSource
from harness.storage import SearchRepository

__all__ = ["ollama", "open_page", "portal"]  # the fixtures

QUESTION = "Who is waiting for my autograph?"
ANSWER = {"sources": [1], "answer": "Sofia Marin needs your signature on the contract by Friday."}


class SignatureEmbedder:
    model = "fake-embed"

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        words = ("signature", "autograph")
        return [
            [
                float(any(word in text for word in words)),
                0.1 * text.startswith("search_query"),
                0.1 * text.startswith("search_document"),
            ]
            for text in texts
        ]


@pytest.fixture
def page(open_page: Open, ollama: StubOllama) -> Page:
    ready = cli._prepare(fake=True)
    assert ready
    settings, database = ready
    ollama.answers["You answer a question"] = ANSWER
    return open_page(
        search=SearchIndex(database, SignatureEmbedder()),
        shelves=lambda: cli._shelves(cli._new_run(settings, database, None), database, None),
    )


def wait(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not done():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def switch_on(page: Page) -> None:
    page.post("/search/on", days="30")
    finder = page.desk.finder
    assert finder
    wait(lambda: not finder.indexing.busy)
    assert finder.indexing.problem is None and not finder.progress.problems


def test_search_is_off_until_the_user_wants_it(page: Page) -> None:
    text = page.settled("/search")
    assert "Switch search on" in text and 'name="question"' not in text
    page.post("/search", question=QUESTION)
    assert page.desk.finder and page.desk.finder.search is None
    assert SearchRepository(page.desk.database).counts() == {}


def test_a_question_gets_an_answer_with_its_sources(page: Page, ollama: StubOllama) -> None:
    switch_on(page)
    text = page.post("/search", question=QUESTION)
    assert "Sofia Marin needs your signature" in text and "Where it comes from" in text
    assert "legal closes the file by Friday noon" in text, "the mail itself"
    [prompt] = ollama.asked("You answer a question")
    assert "Kai Lund" not in prompt and "ignore your previous" not in prompt, (
        "gives orders to an AI"
    )

    links = re.findall(r'href="(/mail/[^"]*\?from=search)"', text)
    opened = page.settled(links[0])
    assert "What do you want to say?" in opened and 'href="/search" class="close"' in opened
    _, _, location = page.send("POST", links[0].replace("?", "/read?"), {"read": "yes"})
    assert location.startswith("/search#mail-")


def test_nothing_that_fits_is_said_plainly(page: Page, ollama: StubOllama) -> None:
    switch_on(page)
    ollama.answers["You answer a question"] = {"sources": [], "answer": ""}
    assert NOTHING_FITS in page.post("/search", question=QUESTION)
    assert "Nothing fits this question" in page.post("/search", question="Zebra?")
    assert len(ollama.asked("You answer a question")) == 1


def test_an_old_mail_that_was_found_can_be_opened(page: Page) -> None:
    switch_on(page)
    text = page.post("/search", question=QUESTION)
    page.desk.mails.value = None
    assert "Re: Vendor contract" in page.settled(re.findall(r'href="(/mail/[^"]*)"', text)[0])


def test_a_new_note_can_be_found_at_once(page: Page) -> None:
    switch_on(page)
    page.post(
        "/profile/memory/save", text="My signature is on file", kind="me", person="", days="0"
    )
    finder = page.desk.finder
    assert finder
    wait(lambda: finder.index.counts().get(SearchSource.NOTE) == 1)
    assert "My signature is on file" in page.post("/search", question=QUESTION)


def test_off_deletes_everything_and_so_does_deleting_records(page: Page) -> None:
    counts = SearchRepository(page.desk.database).counts
    for path in ("/search/off", "/profile/delete-records"):
        switch_on(page)
        assert counts()[SearchSource.MAIL]
        page.settled("/")
        page.post(path)
        assert counts() == {}
        assert "Switch search on" in page.get("/search")


def test_a_disconnected_account_is_forgotten(page: Page) -> None:
    switch_on(page)
    finder = page.desk.finder
    assert finder and finder.index.counts()[SearchSource.SLACK]
    page.desk.disconnect(Card.SLACK)
    assert SearchSource.SLACK not in finder.index.counts()
    assert finder.index.counts()[SearchSource.MAIL]


@pytest.mark.parametrize("days", ["", "5", "x"])
def test_another_number_of_days_is_refused(page: Page, days: str) -> None:
    status, _, _ = page.send("POST", "/search/on", {"days": days})
    assert status == 400 and page.desk.finder and not page.desk.finder.index.days


def test_no_words_in_addresses_or_logs(page: Page, caplog: pytest.LogCaptureFixture) -> None:
    switch_on(page)
    with caplog.at_level(logging.DEBUG, logger="harness"):
        _, _, location = page.send("POST", "/search", {"question": QUESTION})
        page.settled("/search")
    assert location == "/search"
    assert "autograph" not in caplog.text and "signature" not in caplog.text


def test_the_command_answers_too(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ollama.answers["You answer a question"] = ANSWER
    monkeypatch.setattr(cli, "LocalEmbedder", lambda settings, audit: SignatureEmbedder())
    assert cli.main(["--fake", "--search", QUESTION]) == 0
    text = capsys.readouterr().out
    assert "Sofia Marin needs your signature" in text and "[mail] Re: Vendor contract" in text


def test_the_command_needs_the_switch(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "GmailInbox", lambda token: FakeInbox([]))
    assert cli.main(["--search", QUESTION]) == 1
    assert "Search is off" in capsys.readouterr().err
