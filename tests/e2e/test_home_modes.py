"""The simple and the technical mode of `harness --home`, over HTTP with a stub Ollama."""

from __future__ import annotations

import re
import sqlite3
import time

import pytest
from test_home import Open, Page, StubOllama, ollama, open_page, page, portal

from harness import cli
from harness.api.dashboard.server import LocalServer
from harness.api.home.desk import TECHNICAL
from harness.api.home.technical import with_options
from harness.connectors.calendar.google import CalendarSignInNeededError
from harness.connectors.gmail.google import GmailRefusedError
from harness.connectors.slack.api import SlackBusyError
from harness.core.errors import ToolError
from harness.llm import LlmSettings
from harness.schemas import TechnicalSettings
from harness.storage import SettingsRepository

__all__ = ["ollama", "open_page", "page", "portal"]  # the fixtures


def wait_for_prompt(ollama: StubOllama) -> None:
    deadline = time.monotonic() + 30
    while not ollama.prompts:
        assert time.monotonic() < deadline
        time.sleep(0.02)


LISTS = ["runs", "tasks", "calls", "flags"]


def test_it_starts_simple_and_the_switch_is_kept(page: Page) -> None:
    assert ">Agents</a>" not in page.settled("/")
    text = page.post("/profile/mode", on="on")
    assert "You are now in the technical mode." in text
    assert ">Agents</a>" in text and "AI options" in text
    assert page.desk._load_technical().on, "after the next start"
    text = page.post("/profile/mode")
    assert ">Agents</a>" not in text and "AI options" not in text


def test_the_simple_mode_shows_no_agent_page(page: Page) -> None:
    for path in ("/agents", "/agents/runs", "/agents/runs/some-run"):
        assert "belongs to the technical mode" in page.get(path)
    assert page.send("POST", "/agents/search", {"view": "runs"})[0] == 400
    assert page.send("POST", "/profile/options", {"num_ctx": "16384"})[0] == 404
    assert page.desk.technical == TechnicalSettings()


def test_the_agents_page_tells_what_each_agent_did(page: Page) -> None:
    page.settled("/")
    page.post("/profile/mode", on="on")
    text = page.get("/agents")
    email = text[text.index("<b>Email agent</b>") :].partition("</tr>")[0]
    assert "Idle" in email and '<td class="number">1</td><td class="number">0</td>' in email
    synthesizer = text[text.index("<b>Synthesizer</b>") :].partition("</tr>")[0]
    assert "Not used" in synthesizer
    [run, *_] = re.findall(r'<a href="(/agents/runs/\w+)"', text)
    assert "Who worked when" in page.get(run)


def test_an_agent_at_work_is_shown_as_running(open_page: Open, ollama: StubOllama) -> None:
    ollama.wait.clear()
    page = open_page()
    try:
        page.send("POST", "/profile/mode", {"on": "on"})
        wait_for_prompt(ollama)
        text = page.get("/agents")
    finally:
        ollama.wait.set()
    assert text.index("running") < text.index("<b>Critic</b>")
    assert 'content="2"' in text


def test_all_links_of_the_agent_pages_stay_there(page: Page) -> None:
    page.settled("/")
    page.post("/profile/mode", on="on")
    _, _, found = page.send("POST", "/agents/search", {"view": "flags", "words": "orders"})
    assert found.startswith("/agents/flags?search="), "the words are not in the address"
    menu = {
        "/",
        "/mails",
        "/news",
        "/github",
        "/slack",
        "/calendar",
        "/project",
        "/profile",
        "/refresh",
    }
    for path in ["/agents", *(f"/agents/{name}" for name in LISTS), found]:
        text = page.get(path)
        links = set(re.findall(r'<a [^>]*href="([^"]*)"|action="([^"]*)"', text))
        for url in {a or b for a, b in links} - menu:
            assert url.startswith("/agents"), url
            if "action" not in url and url != "/agents/search":
                page.get(url.replace("&amp;", "&"))
    assert page.send("POST", "/refresh", {"back": "/agents"})[2] == "/agents"


def test_options_count_from_the_next_run_and_only_in_the_technical_mode() -> None:
    settings = LlmSettings(model="ollama_chat/fake", num_ctx=6000)
    chosen = TechnicalSettings(on=True, think=True, num_ctx=16384)
    now = with_options(settings, chosen)
    assert now.think and now.num_ctx == 16384 and now.model == settings.model
    assert with_options(settings, chosen.model_copy(update={"on": False})) == settings
    assert with_options(settings, TechnicalSettings(on=True)) == settings


def test_the_command_uses_the_saved_options(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready = cli._prepare(fake=True)
    assert ready
    chosen = TechnicalSettings(on=True, think=True, num_ctx=16384)
    SettingsRepository(ready[1]).set(TECHNICAL, chosen.model_dump_json())

    def ctrl_c(self: LocalServer) -> None:
        wait_for_prompt(ollama)
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(LocalServer, "serve_forever", ctrl_c)
    assert cli.main(["--home", "--fake"]) == 0
    assert ollama.requests[0]["think"] is True
    assert ollama.requests[0]["options"]["num_ctx"] == 16384


def test_what_is_as_in_the_installation_is_not_saved(page: Page) -> None:
    page.post("/profile/mode", on="on")
    page.post("/profile/options", num_ctx="8192")
    assert page.desk.technical == TechnicalSettings(on=True)


def test_options_are_saved(page: Page) -> None:
    page.post("/profile/mode", on="on")
    text = page.post("/profile/options", num_ctx="16384", think="on")
    assert "The AI options are saved" in text
    assert page.desk._load_technical() == TechnicalSettings(on=True, think=True, num_ctx=16384)
    page.post("/profile/mode")
    page.post("/profile/mode", on="on")
    assert page.desk.technical.num_ctx == 16384, "the simple mode does not forget them"


@pytest.mark.parametrize("length", ["100", "x", "-1"])
def test_other_options_are_refused(page: Page, length: str) -> None:
    page.post("/profile/mode", on="on")
    status, text, _ = page.send("POST", "/profile/options", {"num_ctx": length})
    assert status == 400 and "nothing was saved" in text


@pytest.mark.parametrize(
    "error",
    [
        ToolError("search_emails", KeyError()),
        ToolError("read_slack", SlackBusyError()),
        GmailRefusedError("HTTP 403"),
        CalendarSignInNeededError(),
        ValueError("a secret subject"),
    ],
)
def test_errors_have_no_technical_words_in_the_simple_mode(page: Page, error: Exception) -> None:
    text = page.desk.explain(error)
    assert not re.search(r"agent|harness|HTTP|Error|secret", text), text
    page.post("/profile/mode", on="on")
    assert page.desk.explain(error) != text


def test_the_simple_mode_says_what_to_do_without_the_model(
    open_page: Open, ollama: StubOllama
) -> None:
    ollama.down = True
    text = open_page().settled("/")
    assert "The AI on this PC does not answer" in text and "model call failed" not in text


def test_the_protection_page_says_what_was_stopped_and_why(page: Page) -> None:
    page.settled("/")
    simple = page.get("/profile")
    assert "1 message with a hidden or open order to an AI was kept from the AI." in simple
    assert "/agents/protection" not in simple
    page.post("/profile/mode", on="on")
    text = page.get("/agents/protection")
    assert "It has marks that make text look like it comes from the app itself." in text
    assert text.count("Contains text that gives orders to an AI") == 1
    assert re.search(r'<a href="/mail/[0-9a-f]{16}">', text), "leads to the mail"
    assert "search_emails" in text and "At most 4 tool calls" in text
    assert "/agents/protection" in page.get("/profile")


def test_the_profile_page_works_without_the_records(
    page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(*_: object) -> None:
        raise sqlite3.OperationalError

    monkeypatch.setattr("harness.api.home.protection.recently_stopped", busy)
    assert "cannot be read at the moment" in page.get("/profile")
