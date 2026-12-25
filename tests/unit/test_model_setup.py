"""Installing Ollama and the model, with a stand-in for both."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from harness.llm import LlmSettings
from harness.llm.setup import ModelSetup, SetupError, Stage, State

GB = 10**9
DOWNLOAD = [
    {"status": "pulling manifest"},
    {"status": "pulling a", "digest": "a", "total": 3 * GB, "completed": GB},
    {"status": "pulling b", "digest": "b", "total": GB},
    {"status": "pulling a", "digest": "a", "total": 3 * GB, "completed": 3 * GB},
    {"status": "success"},
]


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.models: list[str] = ["other:1b"]
        self.steps: list[dict[str, Any]] = DOWNLOAD
        self.asked: list[object] = []
        self.up = True
        self.remote_host = ""


class _Handler(BaseHTTPRequestHandler):
    server: Server

    def do_GET(self) -> None:
        found = {
            "models": [
                {"name": name, "remote_host": self.server.remote_host}
                for name in self.server.models
            ]
        }
        self._send(200 if self.server.up else 503, json.dumps(found).encode())

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append(request)
        if self.server.steps[-1].get("status") == "success":
            self.server.models.append(request["model"])
        self._send(200, b"".join(json.dumps(step).encode() + b"\n" for step in self.server.steps))

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


class FakeOllama:
    def __init__(self, server: Server, installed: bool, problem: str | None = None) -> None:
        self.server, self.installed, self.problem = server, installed, problem
        self.did: list[str] = []

    def is_installed(self) -> bool:
        return self.installed

    def install(self) -> None:
        self.did.append("install")
        if self.problem:
            raise SetupError(self.problem)
        self.installed = True

    def start(self) -> None:
        self.did.append("start")
        self.server.up = True


@pytest.fixture
def server() -> Iterator[Server]:
    server = Server()
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def make(server: Server, ollama: FakeOllama) -> tuple[ModelSetup, list[State]]:
    settings = LlmSettings(
        model="ollama_chat/bonsai-2:9b", api_base=f"http://127.0.0.1:{server.server_port}"
    )
    setup, told = ModelSetup(settings, ollama, sleep=lambda _: None), list[State]()
    tell = setup._tell

    def listen(stage: Stage, doing: str, percent: int | None = None) -> None:
        tell(stage, doing, percent)
        told.append(setup.state)

    setup._tell = listen  # type: ignore[method-assign]
    return setup, told


def finish(setup: ModelSetup) -> State:
    setup.begin()
    deadline = time.monotonic() + 10
    while setup.state.doing:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return setup.state


def test_everything_is_installed_one_after_the_other(server: Server) -> None:
    server.up = False
    ollama = FakeOllama(server, installed=False)
    setup, told = make(server, ollama)
    assert setup.check().stage is Stage.NO_OLLAMA
    assert finish(setup) == State(Stage.READY)
    assert ollama.did == ["install", "start"]
    assert server.asked == [{"model": "bonsai-2:9b", "stream": True}]
    assert [state.percent for state in told if state.percent is not None] == [33, 25, 75]
    assert told[-1].doing == "Downloading the AI model: 3.0 of 4.0 GB"
    assert setup.check().stage is Stage.READY


def test_only_what_is_missing_is_done(server: Server) -> None:
    ollama = FakeOllama(server, installed=True)
    setup, _ = make(server, ollama)
    assert setup.check().stage is Stage.NO_MODEL
    assert finish(setup).stage is Stage.READY
    assert not ollama.did
    server.up = False
    assert setup.check().stage is Stage.NOT_RUNNING
    assert finish(setup).stage is Stage.READY
    assert ollama.did == ["start"] and len(server.asked) == 1


def test_a_model_that_passes_prompts_on_does_not_count(server: Server) -> None:
    setup, _ = make(server, FakeOllama(server, installed=True))
    server.models.append(setup.model)
    server.remote_host = "https://ollama.com"
    assert setup.check().stage is Stage.NO_MODEL
    server.remote_host = ""
    assert setup.check().stage is Stage.READY


def test_a_problem_is_kept_until_it_works(server: Server) -> None:
    server.up = False
    ollama = FakeOllama(server, installed=False, problem="No room")
    setup, _ = make(server, ollama)
    assert finish(setup) == State(Stage.NO_OLLAMA, problem="No room.")
    assert setup.check().problem == "No room."
    ollama.problem = None
    assert finish(setup) == State(Stage.READY)


def test_a_failed_download_is_explained_in_our_words(server: Server) -> None:
    server.steps = [*DOWNLOAD[:2], {"error": "write C:\\Users\\om: no space left"}]
    setup, _ = make(server, FakeOllama(server, installed=True))
    state = finish(setup)
    assert state.stage is Stage.NO_MODEL and state.problem
    assert "free space" in state.problem and "Users" not in state.problem
    server.steps = DOWNLOAD[:2]  # it just stops
    assert "goes on where it was" in (finish(setup).problem or "")


def test_looking_does_not_wait_and_tells_when_the_model_arrives(server: Server) -> None:
    setup, _ = make(server, FakeOllama(server, installed=True))
    ready = threading.Event()
    setup._on_ready = ready.set
    assert setup.look().stage is Stage.CHECKING
    deadline = time.monotonic() + 10
    while setup.look().stage is Stage.CHECKING:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert setup.look().stage is Stage.NO_MODEL and not ready.is_set()
    server.models.append(setup.model)  # the user got it without us
    assert setup.check().stage is Stage.READY and ready.is_set()
