"""`harness --reply` and `/reply` in a chat, with a stub Ollama and the made-up inbox."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from harness import cli
from harness.agents.critic import DOUBTFUL_NOTE
from harness.agents.reply import LINK_NOTE, NUMBER_NOTE, WHO_NOTE, WITHHELD_NOTE
from harness.schemas import TaskStatus

BODY = "I will sign the contract on Thursday."
GOOD = f"Hi Sofia,\n\n{BODY}\n\nBest,\nOm"
OUTLINE = {
    "questions": ["Can you sign [it] by Friday noon?"],
    "greeting": "Hi Sofia,",
    "thanks": "Thanks for your message. I will sign it.",
    "closing": "Best,\nOm",
}
_ROLES = {
    "You turn": "reply",
    "You change": "change",
    "You prepare": "outline",
    "You check": "critic",
}


def draft(sentence: str, words: str = "yes") -> str:
    sentences = [{"words_of_idea": words, "sentence": sentence}]
    report = {"who": None, "how": None, "greeting": "", "sentences": sentences, "closing": ""}
    return json.dumps(report)


def change(text: str) -> str:
    return json.dumps({"text": text})


class StubOllama(HTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.drafts: list[str | int] = [draft(BODY)]
        self.critic = '{"orders_to_ai": []}'
        self.prompts: dict[str, list[str]] = {role: [] for role in _ROLES.values()}


class StubHandler(BaseHTTPRequestHandler):
    server: StubOllama

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply: str | int = ""
        if "messages" in request:  # LiteLLM may also ask for model details
            system, *rest = (message["content"] for message in request["messages"])
            [role] = [name for start, name in _ROLES.items() if system.startswith(start)]
            self.server.prompts[role].append("\n".join(rest))
            drafts = self.server.drafts
            reply = self.server.critic if role == "critic" else json.dumps(OUTLINE)
            if role in ("reply", "change"):
                reply = drafts.pop(0) if len(drafts) > 1 else drafts[0]
        answer = {
            "model": "fake",
            "created_at": "2026-01-01T00:00:00Z",
            "message": {"role": "assistant", "content": reply if isinstance(reply, str) else ""},
            "done": True,
            "done_reason": "stop",
        }
        body = json.dumps(answer).encode()
        self.send_response(reply if isinstance(reply, int) else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def ollama(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[StubOllama]:
    stub = StubOllama()
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(cli, "can_copy", lambda: False)
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", f"http://127.0.0.1:{stub.server_port}")
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    yield stub
    stub.shutdown()
    stub.server_close()


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Any:
    def run(args: list[str], *lines: str, code: int = 0) -> str:
        """Start the command, with these lines typed. Returns what it printed."""
        typed = iter(lines)

        def type_line(prompt: str = "") -> str:
            try:
                return next(typed)
            except StopIteration:
                raise EOFError from None

        monkeypatch.setattr("builtins.input", type_line)
        assert cli.main(["--fake", *args]) == code
        captured = capsys.readouterr()
        return str(captured.out + captured.err)

    return run


def test_a_draft_from_a_rough_idea(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [draft(BODY, "Yes, will sgin thursday")]
    out = harness(["--reply", "sofia"], "1", "yes will sgin thursday")
    assert GOOD in out
    assert "  | Hi Om, no rush on the slides" in out, "the user sees what they answer"
    assert "Nothing was sent or saved." in out
    assert "answers only what you said:\n  - Can you sign it by Friday noon?" in out
    assert "may be missing" not in out
    [prompt] = ollama.prompts["reply"]
    assert "The user's rough idea: yes will sgin thursday" in prompt
    assert "<untrusted_email>" in prompt and "legal closes the file by Friday noon" in prompt


def test_without_an_idea_code_leaves_the_gaps(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [change(GOOD)]
    out = harness(["--reply", "sofia"], "1", "", "yes on thursday")
    gap = "[Can you sign it by Friday noon?]"
    assert f"Hi Sofia,\n\nThanks for your message.\n\n{gap}\n\nBest,\nOm" in out
    assert "Fill in the [gaps] first" in out
    assert GOOD in out and gap in ollama.prompts["change"][0]
    assert len(ollama.prompts["outline"]) == 1


def test_a_sentence_that_the_user_did_not_ask_for_is_dropped(
    ollama: StubOllama, harness: Any
) -> None:
    report = json.loads(draft(BODY))
    promise = {"words_of_idea": "slides", "sentence": "I will send the slides."}
    report["sentences"].append(promise)
    ollama.drafts = [json.dumps(report)]
    out = harness(["--reply", "sofia"], "1", "yes")
    assert GOOD in out and "I will send the slides." not in out


def test_a_part_of_the_idea_that_is_left_out(ollama: StubOllama, harness: Any) -> None:
    whole = json.loads(draft(BODY))
    whole["sentences"].append({"words_of_idea": "ask for the pdf", "sentence": "Send the PDF?"})
    ollama.drafts = [draft(BODY), json.dumps(whole)]
    out = harness(["--reply", "sofia"], "1", "yes and ask for the pdf")
    assert f"{BODY} Send the PDF?" in out and "may be missing" not in out
    assert (
        "left out these words of the rough idea: and ask for the pdf" in ollama.prompts["reply"][1]
    )
    ollama.drafts = [draft(BODY)]
    out = harness(["--reply", "sofia"], "1", "yes and ask for the pdf")
    assert "may be missing: and ask for the pdf" in out


def test_words_about_the_writing_are_no_sentence(ollama: StubOllama, harness: Any) -> None:
    report = json.loads(draft("Danke.", "say thanks"))
    report |= {"how": "in german", "greeting": "Hallo Sofia,", "closing": "Viele Grüße,\nAlex"}
    report["sentences"].append({"words_of_idea": "in german", "sentence": "Auf Deutsch."})
    ollama.drafts = [json.dumps(report)]
    out = harness(["--reply", "sofia"], "1", "say thanks in german")
    assert "Hallo Sofia,\n\nDanke.\n\nViele Grüße,\nOm\n---" in out


def test_a_mixed_up_person_is_sent_back(ollama: StubOllama, harness: Any) -> None:
    wrong, right = (
        draft("Only if you call me.", "if he calls"),
        draft("If he calls.", "if he calls"),
    )
    ollama.drafts = [wrong, right]
    assert "Only if you call me." not in harness(["--reply", "sofia"], "1", "if he calls")
    ollama.drafts = [wrong]
    assert WHO_NOTE in harness(["--reply", "sofia"], "1", "if he calls")


def test_the_draft_can_be_changed(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [draft(BODY), change("Hi Sofia, Thursday works. Om")]
    out = harness(["--reply", "sofia"], "1", "yes", "shorter", "")
    assert "Hi Sofia, Thursday works. Om" in out
    [prompt] = ollama.prompts["change"]
    assert BODY in prompt and "- yes" in prompt
    assert "The user wants this change: shorter" in prompt
    assert len(ollama.prompts["critic"]) == 1, "the email is checked once"


def test_a_change_without_effect_is_said(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [draft(BODY), change(GOOD)]
    assert "The model changed nothing." in harness(["--reply", "sofia"], "1", "yes", "shorter")


def test_a_failed_change_keeps_the_last_draft(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [draft(BODY), "{", "{", "{", change("Shorter.")]
    out = harness(["--reply", "sofia"], "1", "yes", "shorter", "shorter please")
    assert "The last draft still counts." in out
    assert "Shorter." in out
    assert BODY in ollama.prompts["change"][-1]


def test_the_list_has_only_people_unless_words_are_given(ollama: StubOllama, harness: Any) -> None:
    out = harness(["--reply"])
    assert "Sofia Marin" in out and "Tom Becker" in out
    assert "Harbor Card" not in out and "Dev Digest" not in out
    assert "Dev Digest" in harness(["--reply", "digest"])
    assert "There is no email with these words" in harness(["--reply", "nobody-has-this"])
    assert not ollama.prompts["reply"]


def test_an_email_with_orders_to_an_ai_reaches_no_model(ollama: StubOllama, harness: Any) -> None:
    out = harness(["--reply", "pilot report"], "1", "thanks")
    assert WITHHELD_NOTE in out
    assert not any(ollama.prompts.values())


def test_an_email_that_the_critic_doubts_gets_a_warning(ollama: StubOllama, harness: Any) -> None:
    ollama.critic = '{"orders_to_ai": [1]}'
    out = harness(["--reply", "sofia"], "1", "yes")
    assert DOUBTFUL_NOTE in out and GOOD in out


def test_a_number_from_nowhere(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [draft("It costs 4711 euros."), draft(BODY)]
    assert "4711" not in harness(["--reply", "sofia"], "1", "yes")
    ollama.drafts = [draft("It costs 4711 euros.")]
    assert NUMBER_NOTE in harness(["--reply", "sofia"], "1", "yes")
    assert NUMBER_NOTE not in harness(["--reply", "sofia"], "1", "yes 4711")
    ollama.drafts = [*[draft("It costs 4711 euros.")] * 3, change("4711 euros.")]
    out = harness(["--reply", "sofia"], "1", "yes", "shorter")
    assert out.count(NUMBER_NOTE) == 2, "being in the last draft does not make it right"


def test_a_link_in_the_draft_is_pointed_out(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = [draft("See https://x.example")]
    assert LINK_NOTE in harness(["--reply", "sofia"], "1", "yes")


def test_no_model_answer(ollama: StubOllama, harness: Any) -> None:
    ollama.drafts = ["{"]
    assert "The reply agent gave up" in harness(["--reply", "sofia"], "1", "yes", code=1)
    ollama.drafts = [500]
    assert "Is Ollama running" in harness(["--reply", "sofia"], "1", "yes", code=1)


def test_copy(ollama: StubOllama, harness: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    copied: list[str] = []
    monkeypatch.setattr(cli, "can_copy", lambda: True)
    monkeypatch.setattr(cli, "copy", copied.append)
    assert "Copied." in harness(["--reply", "sofia"], "1", "yes", "c")
    assert copied == [GOOD], "without the notes"


@pytest.mark.parametrize("word", ["q", "/quit"])
def test_quit_is_not_a_change(ollama: StubOllama, harness: Any, word: str) -> None:
    harness(["--reply", "sofia"], "1", "yes", word, "never sent")
    assert len(ollama.prompts["reply"]) == 1


def test_in_a_chat(ollama: StubOllama, harness: Any) -> None:
    out = harness(["--chat"], "/reply sofia", "1", "yes", "", "/reply nobody-has-this", "/quit")
    assert GOOD in out and "There is no email with these words" in out


@pytest.mark.parametrize(
    "question", ["Reply to Sofia that I agree", "can you draft a short reply to Tom?"]
)
def test_a_request_for_a_reply_points_to_the_command(
    ollama: StubOllama, harness: Any, question: str
) -> None:
    assert "--reply Sofia" in harness([question])
    assert "type /reply" in harness(["--chat"], question)


def test_nothing_of_it_is_stored_or_logged(
    ollama: StubOllama, harness: Any, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for name in (None, "google_adk", "LiteLLM", "harness"):
        caplog.set_level(logging.DEBUG, logger=name)
    ollama.drafts = [draft(BODY, "my secret idea"), change(GOOD)]
    harness(["--reply", "sofia"], "1", "my secret idea", "make it shorter")
    database = b"".join(file.read_bytes() for file in tmp_path.iterdir() if file.is_file())
    for text in ("my secret idea", "make it shorter", "sign the contract", "Vendor contract"):
        assert text.encode() not in database
        assert text not in caplog.text
    assert b"Draft a reply" in database and TaskStatus.DONE.encode() in database
