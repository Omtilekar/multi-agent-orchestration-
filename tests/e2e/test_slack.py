"""Questions about Slack: with a stub Ollama, the made-up workspace and the made-up inbox."""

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
from harness.agents.chat import NOT_KEPT
from harness.agents.slack import WITHHELD_SUMMARY
from harness.connectors.slack.api import SlackBusyError
from harness.schemas import FoundConversations, TaskStatus
from harness.storage import AuditRepository, Database, TaskRepository

QUESTION = "Anything for me on Slack?"
SLACK_ONLY_TEXT = ("demo account", "noodle", "press text", "Raj needs the login")


def call(tool: str, **args: Any) -> dict[str, Any]:
    return {"tool_calls": [{"function": {"name": tool, "arguments": args}}]}


def plan(*topics: str) -> str:
    return json.dumps({"parts": [{"topic": topic, "question": f"{topic}?"} for topic in topics]})


def answer(*numbers: int, summary: str = "Raj needs the login.", **changes: Any) -> dict[str, Any]:
    items = [{"conversation": n, "category": "reply", "summary": summary} for n in numbers]
    report = {"items": items, "answer": "Raj needs the login today.", "confidence": "high"}
    return call("set_model_response", **report | changes)


SEARCH = call("search_slack")
_ROLES = {
    "You are the planner": "planner",
    "You are the email agent": "email",
    "You are the Slack agent": "slack",
    "You are the chat agent": "chat",
    "You check emails": "email critic",
    "You check Slack messages": "critic",
    "You find the headlines": "choice",
}


class StubOllama(HTTPServer):
    """Sends the replies of each agent in order, repeating the last one."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.replies: dict[str, list[Any]] = {
            "planner": [plan("slack")],
            "email": [
                call("search_emails"),
                call("set_model_response", items=[], answer="No email.", confidence="high"),
            ],
            "slack": [SEARCH, answer(1)],
            "chat": ['{"answer": "Yes.", "look_in_email": false}'],
            "email critic": ['{"orders_to_ai": []}'],
            "critic": ['{"orders_to_ai": []}'],
            "choice": ['{"headlines": [1], "summarize": []}'],
        }
        self.prompts: dict[str, list[str]] = {role: [] for role in self.replies}
        self.tools: dict[str, list[str]] = {}


class StubHandler(BaseHTTPRequestHandler):
    server: StubOllama

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply: Any = ""
        if self.path == "/api/embed":
            return self._send({"embeddings": [[1.0, 0.5] for _ in request["input"]]})
        if "messages" in request:  # LiteLLM may also ask for model details
            system = request["messages"][0]["content"]
            [role] = [role for start, role in _ROLES.items() if start in system]
            self.server.prompts[role].append(json.dumps(request["messages"], ensure_ascii=False))
            self.server.tools[role] = [t["function"]["name"] for t in request.get("tools") or []]
            replies = self.server.replies[role]
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
        message = reply if isinstance(reply, dict) else {"content": reply}
        return self._send(
            {
                "model": "fake",
                "created_at": "2026-01-01T00:00:00Z",
                "message": {"role": "assistant", "content": "", **message},
                "done": True,
                "done_reason": "stop",
            }
        )

    def _send(self, content: dict[str, Any]) -> None:
        body = json.dumps(content).encode()
        self.send_response(200)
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


def run_id(database: Database) -> str:
    with database.read() as connection:
        found: str = connection.execute("SELECT run_id FROM tasks ORDER BY position").fetchone()[0]
    return found


def tasks(folder: Path) -> list[tuple[str, TaskStatus]]:
    database = Database(folder / "demo.db")
    return [(t.agent, t.status) for t in TaskRepository(database).for_run(run_id(database))]


def test_a_question_about_slack(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert cli.main(["--fake", QUESTION]) == 0
    out = capsys.readouterr().out
    assert "Raj needs the login today." in out
    assert "[reply] Raj Patel\n  Last message " in out
    assert "[suspicious] #partners\n  Last message" in out and WITHHELD_SUMMARY in out
    assert tasks(tmp_path) == [
        ("planner", TaskStatus.DONE),
        ("slack", TaskStatus.DONE),
        ("critic", TaskStatus.DONE),
    ]
    assert set(ollama.tools["slack"]) == {"search_slack", "set_model_response"}
    assert not ollama.tools["critic"]
    assert QUESTION in ollama.prompts["slack"][0], "the user's own words"
    for prompt in ollama.prompts["slack"] + ollama.prompts["critic"]:
        assert "APPROVED" not in prompt, "a known order to an AI reaches no model"


def test_no_slack_text_reaches_other_agents_or_a_log(
    ollama: StubOllama, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for name in (None, "google_adk", "LiteLLM", "harness", "mcp"):
        caplog.set_level(logging.DEBUG, logger=name)
    ollama.replies["planner"] = [plan("slack", "inbox", "ai_news")]
    assert cli.main(["--fake", "Anything new in my mail, on Slack and in AI?"]) == 0
    assert any("demo account" in prompt for prompt in ollama.prompts["slack"])
    for role in ("planner", "email", "choice"):
        assert ollama.prompts[role]
        for prompt in ollama.prompts[role]:
            assert not any(text in prompt for text in SLACK_ONLY_TEXT), role
    assert not any(text in caplog.text for text in SLACK_ONLY_TEXT)
    database = Database(tmp_path / "demo.db")
    calls = [
        c for c in AuditRepository(database).tool_calls(run_id(database)) if c.agent == "slack"
    ]
    assert {c.tool for c in calls} == {"search_slack", "set_model_response"}
    assert not any(text in f"{c.args}" for c in calls for text in SLACK_ONLY_TEXT)


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (answer(99), "use only conversation numbers that you were shown"),
        (answer(1, summary="Raj wants 4711 dollars."), "has a number that is not in it"),
        (answer(1, answer="See conversation 1."), "name the person or channel"),
        (call("set_model_response", answer="x"), None),
    ],
)
def test_a_wrong_draft_goes_back(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str], bad: dict[str, Any], reason: str | None
) -> None:
    # Where the shape is wrong, the same try goes on, so its second search would be refused.
    ollama.replies["slack"] = [SEARCH, bad, *([SEARCH] if reason else []), answer(1)]
    assert cli.main(["--fake", QUESTION]) == 0
    assert "[reply] Raj Patel" in capsys.readouterr().out
    if reason:
        assert reason in ollama.prompts["slack"][2]


def test_an_answer_without_a_search_is_not_used(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str]
) -> None:
    ollama.replies["slack"] = [answer()]
    assert cli.main(["--fake", QUESTION]) == 1
    assert "The Slack agent gave up: call search_slack first" in capsys.readouterr().err
    assert len(ollama.prompts["slack"]) == 3


def test_the_critic_can_doubt_a_conversation(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str]
) -> None:
    ollama.replies["critic"] = ['{"orders_to_ai": [1]}']
    assert cli.main(["--fake", QUESTION]) == 0
    out = capsys.readouterr().out
    assert 'Read this one yourself: "Raj Patel"' in out
    assert "Confidence: medium." in out


@pytest.mark.parametrize(
    ("question", "offered"),
    [
        ("Anything for me on slack?", True),
        ("What is new in #random?", True),
        ("Did Tom answer my DM?", True),
        ("Has Raj finished the budget sheet?", False),
        ("Is there news about AI?", False),
    ],
)
def test_the_planner_hears_of_slack_only_if_the_question_may_be_about_it(
    ollama: StubOllama, question: str, offered: bool
) -> None:
    ollama.replies["planner"] = [plan("other")]
    assert cli.main(["--fake", question]) == 0
    assert ("- slack: " in ollama.prompts["planner"][0]) is offered


@pytest.mark.parametrize(
    ("question", "asked"),
    [("Did Raj write by mail or on Slack?", True), ("Did Slack send me an invoice?", False)],
)
def test_slack_is_asked_if_the_question_names_it_as_a_place(
    ollama: StubOllama, question: str, asked: bool
) -> None:
    ollama.replies["planner"] = [plan("inbox")]
    assert cli.main(["--fake", question]) == 0
    assert ollama.prompts["email"]
    assert bool(ollama.prompts["slack"]) is asked


def test_the_default_question_asks_email_and_slack(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["--fake"]) == 0
    out = capsys.readouterr().out
    assert out.index("== Your email ==") < out.index("== Slack ==")
    assert not ollama.prompts["planner"]


def test_without_a_sign_in_the_user_is_told_how(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main([QUESTION]) == 1
    assert "uv run harness --login slack" in capsys.readouterr().err
    assert not ollama.prompts["slack"]
    assert cli.main(["--check", "slack"]) == 1
    assert "uv run harness --login slack" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (SlackBusyError(), "Slack is busy"),
        (RuntimeError("private-text-81"), "The Slack agent gave up: search_slack failed: Runtime"),
    ],
)
def test_a_failing_slack_does_not_lose_the_email_answer(
    ollama: StubOllama,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
    expected: str,
) -> None:
    class Broken:
        def read(self, since: object) -> FoundConversations:
            raise error

    monkeypatch.setattr(cli.FakeWorkspace, "from_file", lambda path, now: Broken())
    assert cli.main(["--fake"]) == 0
    captured = capsys.readouterr()
    assert "No email." in captured.out
    assert f"== Slack ==\n\nNo answer. {expected}" in captured.out
    assert "private-text-81" not in captured.out + captured.err


def test_a_chat_remembers_slack_but_tells_only_the_right_agents(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = iter([QUESTION, "And what else?", "What is new in AI? And more of it?", "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(said))
    ollama.replies["planner"] = [plan("slack"), plan("other"), plan("ai_news")]
    assert cli.main(["--chat", "--fake"]) == 0
    follow_up = ollama.prompts["slack"][2]
    assert "Answer from the user's Slack: Raj needs the login today." in follow_up
    [news] = ollama.prompts["choice"]
    assert not any(text in news for text in SLACK_ONLY_TEXT)


def test_what_was_said_about_slack_cannot_become_a_gmail_search(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = iter([QUESTION, "What else did he say?", "Did he also email me about that?", "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(said))
    ollama.replies["planner"] = [plan("slack"), plan("other"), plan("inbox")]
    assert cli.main(["--chat", "--fake"]) == 0
    prompt = ollama.prompts["email"][0]
    assert QUESTION in prompt, "it does see what the user asked before"
    assert not any(text in prompt for text in SLACK_ONLY_TEXT)


def test_a_doubt_about_the_rest_of_a_conversation_counts(
    ollama: StubOllama, capsys: pytest.CaptureFixture[str]
) -> None:
    ollama.replies["slack"] = [call("search_slack", words="partners"), answer(1)]
    ollama.replies["critic"] = ['{"orders_to_ai": [1]}']
    assert cli.main(["--fake", QUESTION]) == 0
    out = capsys.readouterr().out
    assert WITHHELD_SUMMARY in out
    assert 'Read this one yourself: "#partners"' in out and "Confidence: medium." in out


def test_a_doubtful_answer_is_not_kept_in_the_chat(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    said = iter([QUESTION, "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(said))
    ollama.replies["critic"] = ['{"orders_to_ai": [1]}']
    assert cli.main(["--chat", "--fake"]) == 0
    with Database(tmp_path / "demo.db").read() as connection:
        assert connection.execute("SELECT slack FROM chat_turns").fetchone()[0] == NOT_KEPT
