"""The embedding call: what is sent, and that nothing leaks when it fails."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from harness.llm import LlmSettings, LocalEmbedder, ModelCallError, run_context
from harness.llm.gpu_lock import GPU_LOCK
from harness.schemas import ModelCallRecord, ModelCallStatus, SpanRecord


class Server(HTTPServer):
    status = 200
    reply: Any = None
    location: str | None = None

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.requests: list[tuple[str, dict[str, Any], bool]] = []


class Handler(BaseHTTPRequestHandler):
    server: Server

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, body, GPU_LOCK.locked))
        reply = self.server.reply or {
            "embeddings": [[1.0, 2.0] for _ in body["input"]],
            "prompt_eval_count": 7,
        }
        data = json.dumps(reply).encode()
        self.send_response(self.server.status)
        if self.server.location:
            self.send_header("Location", self.server.location)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


class Recorder:
    def __init__(self) -> None:
        self.calls: list[ModelCallRecord] = []

    def record(self, call: ModelCallRecord) -> None:
        self.calls.append(call)

    def record_span(self, span: SpanRecord) -> None:
        pass


@pytest.fixture
def server() -> Iterator[Server]:
    running = Server()
    threading.Thread(target=running.serve_forever, daemon=True).start()
    yield running
    running.shutdown()
    running.server_close()


def embed(server: Server, recorder: Recorder, *texts: str) -> list[list[float]]:
    settings = LlmSettings(
        model="ollama_chat/fake", api_base=f"http://127.0.0.1:{server.server_port}"
    )
    with run_context("run-1"):
        return asyncio.run(LocalEmbedder(settings, recorder).embed(texts))


def test_texts_go_to_the_local_model_one_call_at_a_time(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")  # would fail if it were used
    monkeypatch.setenv("NO_PROXY", "")
    recorder = Recorder()
    assert embed(server, recorder, "a", "b") == [[1.0, 2.0], [1.0, 2.0]]
    [(path, body, locked)] = server.requests
    assert path == "/api/embed"
    assert body == {"model": "nomic-embed-text", "input": ["a", "b"], "options": {"num_gpu": 0}}
    assert locked
    [call] = recorder.calls
    assert (call.run_id, call.model, call.status) == ("run-1", "nomic-embed-text", "ok")
    assert call.prompt_tokens == 7


@pytest.mark.parametrize(
    ("status", "reply", "location"),
    [
        (404, {"error": "private-text-81"}, None),
        (200, {"embeddings": []}, None),
        (200, {"embeddings": [["private-text-81"]]}, None),
        (307, {}, "http://127.0.0.1:1/elsewhere"),
    ],
)
def test_a_failure_holds_no_text(
    server: Server, status: int, reply: Any, location: str | None
) -> None:
    server.status, server.reply, server.location = status, reply, location
    recorder = Recorder()
    with pytest.raises(ModelCallError) as caught:
        embed(server, recorder, "private-text-81")
    assert "private-text-81" not in str(caught.value)
    assert caught.value.__context__ is None
    assert caught.value.status_code == (status if status != 200 else None)
    assert [call.status for call in recorder.calls] == [ModelCallStatus.ERROR]
    assert not GPU_LOCK.locked


@pytest.mark.parametrize("name", ["x:cloud", "http://elsewhere/x y", ""])
def test_a_cloud_model_is_refused(name: str) -> None:
    with pytest.raises(ValueError, match=r"Ollama cloud|must look like"):
        LlmSettings(model="ollama_chat/fake", embed_model=name)


def test_the_name_comes_from_the_environment() -> None:
    settings = LlmSettings.from_env({"HARNESS_MODEL": "ollama_chat/a", "HARNESS_EMBED_MODEL": "b"})
    assert settings.embed_model == "b"
