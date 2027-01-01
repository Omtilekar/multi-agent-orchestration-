"""Which model an agent uses, and what happens if the small one does not manage."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from harness.agents.planner import make_plan
from harness.agents.run import Run
from harness.connectors.gmail import FakeInbox
from harness.core.guard import MAX_WORK_CALLS
from harness.core.rights import RIGHTS
from harness.core.task_board import TaskBoard
from harness.llm import LlmSettings, ModelCallError, settings_for
from harness.llm.model_choice import EASY
from harness.schemas import Plan, Specialist
from harness.storage import AuditRepository, Database, HistoryRepository, TaskRepository

BIG, SMALL = "ollama_chat/big", "ollama_chat/small"
GOOD = '{"parts": [{"question": "Is there AI news?", "topic": "ai_news"}]}'


class Stub(HTTPServer):
    """An Ollama where each model has one reply. A number is an HTTP error."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.replies: dict[str, str | int] = {"big": GOOD, "small": GOOD}
        self.asked: list[str] = []


class Handler(BaseHTTPRequestHandler):
    server: Stub

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply: str | int = ""
        if "messages" in request:
            self.server.asked.append(request["model"])
            reply = self.server.replies[request["model"]]
        answer = {
            "model": "fake",
            "created_at": "2026-01-01T00:00:00Z",
            "message": {"role": "assistant", "content": reply},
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
def ollama() -> Iterator[Stub]:
    stub = Stub()
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    yield stub
    stub.shutdown()
    stub.server_close()


@pytest.fixture
def run(ollama: Stub, tmp_path: Path) -> Run:
    database = Database(tmp_path / "demo.db")
    url = f"http://127.0.0.1:{ollama.server_port}"
    return Run(
        run_id="run-1",
        inbox=FakeInbox([]),
        settings=LlmSettings(model=BIG, small_model=SMALL, api_base=url, timeout_s=15),
        audit=AuditRepository(database),
        board=TaskBoard(TaskRepository(database)),
        now=datetime(2027, 3, 9, 9, tzinfo=UTC),
    )


def plan(run: Run) -> Plan:
    return asyncio.run(make_plan(run, "Is there AI news?"))


def test_easy_work_goes_to_the_small_model(run: Run, ollama: Stub, tmp_path: Path) -> None:
    assert plan(run).agents == {Specialist.NEWS}
    assert ollama.asked == ["small"]
    spans = HistoryRepository(Database(tmp_path / "demo.db")).run_spans("run-1")
    assert [span.name for span in spans if span.kind == "model"] == ["small"]


def test_an_answer_that_cannot_be_used_goes_to_the_main_model(run: Run, ollama: Stub) -> None:
    ollama.replies["small"] = '{"parts": []}'
    result = plan(run)
    assert result.agents == {Specialist.NEWS} and not result.fallback
    assert ollama.asked == ["small", "big"]


def test_a_missing_small_model_is_tried_once_in_a_run(run: Run, ollama: Stub) -> None:
    ollama.replies["small"] = 404
    assert plan(run).agents == plan(run).agents == {Specialist.NEWS}
    assert ollama.asked == ["small", "big", "big"]


def test_the_main_model_is_no_way_around_the_limit(run: Run, ollama: Stub) -> None:
    run.begin("planner", "x")
    for _ in range(MAX_WORK_CALLS):
        run._budget.take()
    with pytest.raises(ModelCallError):
        plan(run)
    assert ollama.asked == []


@pytest.mark.parametrize("small", [None, BIG])
def test_without_a_small_model_nothing_changes(small: str | None) -> None:
    settings = LlmSettings(model=BIG, small_model=small)
    assert all(settings_for(agent, settings) is settings for agent in RIGHTS)


def test_what_writes_about_mail_or_has_a_tool_stays_with_the_main_model() -> None:
    settings: Any = LlmSettings(model=BIG, small_model=SMALL)
    writers = {"email", "slack", "critic", "summary", "reply", "search", "memory", "synthesizer"}
    assert not EASY & writers and set(RIGHTS) >= EASY
    assert not EASY & {"alike", "relevance"}, "measured: worse than the main model"
    assert not any(RIGHTS[agent].tools for agent in EASY)
    assert all(settings_for(agent, settings).model == BIG for agent in writers)
