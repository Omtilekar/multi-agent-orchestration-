"""Whole chats: with a stub Ollama, the made-up inbox and a real MCP server process."""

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
from harness.schemas import EmailCategory

EMAIL_ONLY_TEXT = ("Maya", "oakfield", "Call the school")


def plan(*parts: tuple[str, str]) -> str:
    return json.dumps({"parts": [{"topic": t, "question": q} for t, q in parts]})


INBOX, NEWS, OTHER = (plan((topic, "x")) for topic in ("inbox", "ai_news", "other"))
SEARCH = {"tool_calls": [{"function": {"name": "search_emails", "arguments": {"days": 7}}}]}
REPORT = {
    "answer": "Call the school.",
    "items": [{"email": 1, "category": EmailCategory.URGENT, "summary": "Maya has a fever."}],
    "confidence": "high",
}
EMAIL_ANSWER = {
    "tool_calls": [{"function": {"name": "set_model_response", "arguments": REPORT}}],
}
_ROLES = {
    "You are the planner": "planner",
    "You are the email agent": "email",
    "You check emails": "critic",
    "You find the headlines": "choice",
    "You summarize one AI news article": "summary",
    "You are the chat agent": "chat",
}


class StubOllama(HTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.plans: list[str] = []
        self.can_embed = True
        self.replies: dict[str, Any] = {
            "critic": '{"orders_to_ai": []}',
            "choice": '{"headlines": [2], "summarize": [1]}',
            "summary": '{"summary": "Quillmind released Quill-4B.", "points": []}',
            "chat": '{"answer": "It was about the school.", "look_in_email": false}',
        }
        self.prompts: dict[str, list[str]] = {role: [] for role in _ROLES.values()}
        self.embedded: list[str] = []


class StubHandler(BaseHTTPRequestHandler):
    server: StubOllama

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            self.server.embedded += request["input"]
            if not self.server.can_embed:
                return self._send(404, {"error": "model not found"})
            return self._send(200, {"embeddings": [[1.0, 0.5] for _ in request["input"]]})
        message: dict[str, Any] = {"content": ""}
        if "messages" in request:  # LiteLLM may also ask for model details
            messages = request["messages"]
            [role] = [name for start, name in _ROLES.items() if start in messages[0]["content"]]
            self.server.prompts[role].append(json.dumps(messages, ensure_ascii=False))
            if role == "planner":
                message = {"content": self.server.plans.pop(0)}
            elif role == "email":
                message = EMAIL_ANSWER if messages[-1]["role"] == "tool" else SEARCH
            else:
                message = {"content": self.server.replies[role]}
        return self._send(
            200,
            {
                "model": "fake",
                "created_at": "2026-01-01T00:00:00Z",
                "message": {"role": "assistant", "content": "", **message},
                "done": True,
                "done_reason": "stop",
            },
        )

    def _send(self, status: int, answer: dict[str, Any]) -> None:
        body = json.dumps(answer).encode()
        self.send_response(status)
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
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", f"http://127.0.0.1:{stub.server_port}")
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    yield stub
    stub.shutdown()
    stub.server_close()


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Any:
    def run(*lines: str) -> str:
        """One start of the command, with these lines typed. Returns what it printed."""
        typed = iter(lines)

        def type_line(prompt: str = "") -> str:
            try:
                return next(typed)
            except StopIteration:
                raise EOFError from None

        monkeypatch.setattr("builtins.input", type_line)
        assert cli.main(["--fake", "--chat"]) == 0
        captured = capsys.readouterr()
        return str(captured.out + captured.err)

    return run


def test_a_follow_up_knows_what_was_said(ollama: StubOllama, chat: Any) -> None:
    ollama.plans = [INBOX, INBOX]
    out = chat("What does the school want?", "And when is it due?", "/quit", "never asked")
    assert out.count("Call the school.") == 2
    first, second = ollama.prompts["email"][0], ollama.prompts["email"][2]
    assert "untrusted_chat" not in first
    assert "What does the school want?" in second and "Maya has a fever." in second
    assert "Question: And when is it due?" in second


def test_memory_survives_a_restart(ollama: StubOllama, chat: Any) -> None:
    ollama.plans = [INBOX, OTHER]
    chat("What does the school want?")
    out = chat("What did I ask you about Maya yesterday?")
    assert "It was about the school." in out
    assert "No email, Slack or news was searched." in out
    [prompt] = ollama.prompts["chat"]
    assert "Maya has a fever." in prompt and "(today)" in prompt


def test_no_email_text_reaches_the_planner_the_news_agent_or_a_log(
    ollama: StubOllama, chat: Any, caplog: pytest.LogCaptureFixture
) -> None:
    for name in (None, "google_adk", "LiteLLM", "harness", "mcp"):
        caplog.set_level(logging.DEBUG, logger=name)
    ollama.plans = [
        INBOX,
        NEWS,
        plan(("ai_news", "What is the first one about?"), ("other", "Thanks")),
    ]
    out = chat("What needs doing?", "Is there news about it?", "What is the first one about?")
    assert out.count("Quillmind released Quill-4B.") == 2
    assert "Maya" in ollama.prompts["chat"][0], "the chat agent may see it"
    for role in ("planner", "choice", "summary"):
        for prompt in ollama.prompts[role]:
            assert not any(text.casefold() in prompt.casefold() for text in EMAIL_ONLY_TEXT)
    assert not any(text.casefold() in caplog.text.casefold() for text in EMAIL_ONLY_TEXT)
    first, second = ollama.prompts["choice"]
    assert "What you answered before" not in first
    assert "What needs doing?" not in ollama.prompts["planner"][1]
    assert "What needs doing?" not in first + second, "that question was for the email agent"
    assert "Quillmind released Quill-4B." in second and "Is there news about it?" in second


def test_a_follow_up_goes_to_who_answered_before(ollama: StubOllama, chat: Any) -> None:
    ollama.plans = [INBOX, OTHER, OTHER, NEWS, OTHER]
    chat("What does the school want?", "What about Raj?", "Thanks, that helps", "AI news?", "Why?")
    assert len(ollama.prompts["email"]) == 4
    assert len(ollama.prompts["chat"]) == 1
    assert len(ollama.prompts["choice"]) == 2


def test_the_chat_agent_passes_on_what_may_be_in_the_email(ollama: StubOllama, chat: Any) -> None:
    ollama.replies["chat"] = '{"answer": "I do not know.", "look_in_email": true}'
    ollama.plans = [OTHER, OTHER]
    out = chat("What does the school want?", "And when?")
    assert "I do not know." not in out
    assert out.count("Call the school.") == 2, "the second one goes to the email agent directly"
    assert len(ollama.prompts["chat"]) == 1


def test_a_question_that_stands_alone_gets_no_earlier_chats(ollama: StubOllama, chat: Any) -> None:
    ollama.plans = [INBOX, INBOX]
    chat("What does the school want?", "Did Raj write to me today?")
    assert "untrusted_chat" not in ollama.prompts["email"][2]


def test_a_sender_kind_as_category_does_not_end_the_run(
    ollama: StubOllama, chat: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bonsai mixes up the two lists, and then repeats the refused answer until the run ends."""
    monkeypatch.setitem(REPORT["items"][0], "category", "person")  # type: ignore[index]
    ollama.plans = [INBOX]
    out = chat("Did the school write to me today?")
    assert "Call the school." in out
    assert "[urgent]" in out or "[reply]" in out


def test_a_missing_embedding_model_is_explained_once(ollama: StubOllama, chat: Any) -> None:
    ollama.can_embed = False
    ollama.plans = [INBOX, INBOX, INBOX]
    out = chat("What does the school want?", "And when?", "And why?")
    assert out.count("ollama pull nomic-embed-text") == 1
    assert out.count("Call the school.") == 3


def test_a_failed_question_does_not_end_the_chat(ollama: StubOllama, chat: Any) -> None:
    ollama.replies["chat"] = "{"
    ollama.plans = [OTHER, INBOX]
    out = chat("Thanks", "What does the school want?")
    assert "The chat agent gave up" in out
    assert "Call the school." in out


def test_a_number_from_nowhere_is_pointed_out(ollama: StubOllama, chat: Any) -> None:
    ollama.replies["chat"] = '{"answer": "It costs 4711 euros.", "look_in_email": false}'
    ollama.plans = [OTHER]
    assert "A number in it is not from our chats" in chat("What does it cost?")


def test_forget(ollama: StubOllama, chat: Any, tmp_path: Path) -> None:
    ollama.plans = [INBOX, OTHER]
    out = chat("What does the school want?", "/forget", "no", "/forget", "yes", "/help")
    assert "Nothing was deleted." in out
    assert "Deleted 1 saved answers." in out
    assert "/quit stops the chat" in out
    assert b"Maya has a fever" not in (tmp_path / "demo.db").read_bytes()
    chat("What did I ask you yesterday?")
    assert "There are no earlier chats about this." in ollama.prompts["chat"][0]


def test_chat_takes_no_question(ollama: StubOllama, chat: Any) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--chat", "x"])
    assert "too long" in chat("x" * 1001)


def test_the_chat_saves_what_it_is_told_to_remember(ollama: StubOllama, chat: Any) -> None:
    out = chat("Remember that my landlord is Maria", "/remember No calls before 10", "/remember")
    assert out.count("You can change or delete it") == 2 and "Not saved: Type what" in out
    assert not ollama.prompts["planner"], "no model takes part"
    ollama.plans = [OTHER, INBOX, NEWS]
    chat("Who is my landlord?", "And what about her mail?", "Any news?")
    assert "my landlord is Maria" in ollama.prompts["chat"][0]
    others = "".join(p for role in ("planner", "email", "choice") for p in ollama.prompts[role])
    assert "is Maria" not in others and "No calls before" not in others, (
        "agents that search or read public sites get no notes"
    )
