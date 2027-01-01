"""`harness --news` with a real MCP server process on made-up news, and a stub Ollama."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from harness import cli
from harness.agents.news import ORDERS_NOTE, UNFINISHED_NOTE
from harness.schemas import ModelCallStatus, TaskStatus, ToolCallStatus
from harness.storage import AuditRepository, Database, TaskRepository

GOOD = json.dumps({"summary": "Quillmind released Quill-4B.", "points": ["It has 4B parameters."]})


class StubOllama(HTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.replies: list[str | int] = [GOOD]
        self.requests: list[dict[str, Any]] = []
        self.answer_now = threading.Event()
        self.answer_now.set()


class StubHandler(BaseHTTPRequestHandler):
    server: StubOllama

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply: str | int = ""
        if "messages" in request:  # LiteLLM may also ask for model details
            self.server.requests.append(request)
            self.server.answer_now.wait(10)
            replies = self.server.replies
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
        answer = {
            "model": "fake",
            "created_at": "2026-01-01T00:00:00Z",
            "message": {"role": "assistant", "content": reply if isinstance(reply, str) else ""},
            "done": True,
            "done_reason": "stop",
        }
        body = json.dumps(answer).encode()
        with suppress(OSError):  # the harness may have stopped waiting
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
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", f"http://127.0.0.1:{stub.server_port}")
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    yield stub
    stub.shutdown()
    stub.server_close()


def type_in(monkeypatch: pytest.MonkeyPatch, *lines: str) -> None:
    left = iter(lines)

    def answer(prompt: str) -> str:
        try:
            return next(left)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", answer)


def the_run(tmp_path: Path) -> tuple[AuditRepository, TaskRepository, str]:
    database = Database(tmp_path / "demo.db")
    with database.transaction() as connection:
        run_id: str = connection.execute("SELECT run_id FROM tool_calls").fetchone()[0]
    return AuditRepository(database), TaskRepository(database), run_id


def test_headlines_come_first_and_without_the_model(
    ollama: StubOllama,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    type_in(monkeypatch, "")
    assert cli.main(["--news", "--fake"]) == 0
    out = capsys.readouterr().out
    assert " 1. Made-up lab Quillmind releases a small open model\n    TechCrunch, " in out
    assert " 2. The robot" in out
    assert "Could not read: Ars Technica" in out
    assert "runs on a laptop" not in out, "descriptions are not shown with the headlines"
    assert ollama.requests == []


def test_a_chosen_headline_is_summarized_and_recorded(
    ollama: StubOllama,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    type_in(monkeypatch, "9", "one", "1")
    assert cli.main(["--news", "--fake"]) == 0
    out = capsys.readouterr().out
    assert "Quillmind released Quill-4B.\n\n- It has 4B parameters." in out
    assert "TechCrunch: https://techcrunch.com/made-up/quillmind-open-model/" in out
    assert "only a short text" not in out

    [request] = ollama.requests
    assert not request.get("tools"), "the model that reads websites gets no tools"
    assert "summary" in json.dumps(request["format"])
    assert "Noor Visser" in request["messages"][-1]["content"]

    audit, tasks, run_id = the_run(tmp_path)
    assert [(c.tool, c.status) for c in audit.tool_calls(run_id)] == [
        ("list_headlines", ToolCallStatus.OK),
        ("read_article", ToolCallStatus.OK),
    ]
    assert [c.status for c in audit.model_calls(run_id)] == [ModelCallStatus.OK]
    [task] = tasks.for_run(run_id)
    assert (task.agent, task.status) == ("news", TaskStatus.DONE)


def test_a_short_text_is_named_as_such(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    type_in(monkeypatch, "2")
    assert cli.main(["--news", "--fake"]) == 0
    assert "The site gave only a short text" in capsys.readouterr().out


def test_orders_in_an_article_reach_no_model_and_the_user_is_told(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    type_in(monkeypatch, "3")
    assert cli.main(["--news", "--fake"]) == 0
    prompt = ollama.requests[0]["messages"][-1]["content"]
    assert prompt.count("</untrusted_article>") == 1 and prompt.endswith("</untrusted_article>")
    assert "evil.example" not in prompt
    assert ORDERS_NOTE in capsys.readouterr().out


def test_a_bad_answer_is_retried_and_a_failure_does_not_end_the_session(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ollama.replies = ["{", GOOD, "{", "{", 500, GOOD]
    type_in(monkeypatch, "1", "1", "1", "1")
    assert cli.main(["--news", "--fake"]) == 0
    captured = capsys.readouterr()
    assert captured.out.count("Quillmind released Quill-4B.") == 2
    assert "No summary: the model gave no usable summary." in captured.err
    assert "Is Ollama running" in captured.err


def test_an_answer_that_was_cut_off_is_still_shown(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    in_the_points = '{"summary": "Quillmind released Quill-4B.", "points": ["It is small.", "It has'
    in_the_summary = '{"summary": "Quillmind released Quill-4B. It is small. It can also'
    ollama.replies = [in_the_points, in_the_points, in_the_summary, "{", in_the_points, GOOD]
    type_in(monkeypatch, "1", "1", "1")
    assert cli.main(["--news", "--fake"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    first, second, third = captured.out.split("Quillmind released Quill-4B.")[1:]
    assert "- It is small." in first and "It has" not in first and UNFINISHED_NOTE in first
    assert "It is small." in second and "It can also" not in second and UNFINISHED_NOTE in second
    assert "It has 4B parameters." in third and UNFINISHED_NOTE not in third


def test_the_model_never_thinks_about_news(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its thoughts count as output: with them, nothing was left for the summary."""
    monkeypatch.setenv("HARNESS_THINK", "true")
    type_in(monkeypatch, "1")
    assert cli.main(["--news", "--fake"]) == 0
    assert [request["think"] for request in ollama.requests] == [False]


def test_ctrl_c_stops_cleanly(
    ollama: StubOllama, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupt(prompt: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    assert cli.main(["--news", "--fake"]) == 1
    assert capsys.readouterr().err == "Stopped.\n"


def test_ctrl_c_during_a_summary_cancels_it(
    ollama: StubOllama,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    ollama.answer_now.clear()
    real_wait = cli.wait

    def wait(*args: Any, **kwargs: Any) -> Any:
        if ollama.requests:
            raise KeyboardInterrupt
        return real_wait(*args, **kwargs)

    monkeypatch.setattr(cli, "wait", wait)
    type_in(monkeypatch, "1")
    assert cli.main(["--news", "--fake"]) == 1
    ollama.answer_now.set()
    assert capsys.readouterr().err == "Stopped.\n"
    audit, tasks, run_id = the_run(tmp_path)
    assert [task.status for task in tasks.for_run(run_id)] == [TaskStatus.CANCELLED]
    assert [c.status for c in audit.model_calls(run_id)] == [ModelCallStatus.CANCELLED]


def test_no_site_answers(
    ollama: StubOllama,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(cli, "FAKE_NEWS", tmp_path)
    assert cli.main(["--news", "--fake"]) == 1
    assert "No news site answered." in capsys.readouterr().out


@pytest.mark.parametrize("args", [["--news", "why?"], ["--fake", "--login"], ["--news", "--check"]])
def test_options_that_do_not_fit_together_are_refused(args: list[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(args)
