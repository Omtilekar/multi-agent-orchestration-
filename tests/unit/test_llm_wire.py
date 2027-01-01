"""Where prompts really go: the full LiteLLM HTTP stack against stub servers on this machine."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from google.adk.agents import LlmAgent
from google.adk.models.llm_request import LlmRequest
from google.adk.runners import InMemoryRunner
from google.genai import types

from harness.llm import LlmSettings, LocalLlm, ModelCallError
from harness.schemas import ModelCallRecord, SpanRecord

PROMPT = "prompt-fixture-7f3a"
ANSWER = {
    "model": "fake",
    "created_at": "2026-01-01T00:00:00Z",
    "message": {"role": "assistant", "content": "hi"},
    "done": True,
    "done_reason": "stop",
    "prompt_eval_count": 3,
    "eval_count": 1,
}


class NullRecorder:
    def record(self, call: ModelCallRecord) -> None:
        pass

    def record_span(self, span: SpanRecord) -> None:
        pass


class Stub(HTTPServer):
    """Answers like Ollama, or with `status`: an error echoing the request, or a redirect."""

    def __init__(self, status: int = 200, location: str = "") -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.status = status
        self.location = location
        self.bodies: list[str] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class StubHandler(BaseHTTPRequestHandler):
    server: Stub

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.server.bodies.append(body)
        reply = json.dumps(ANSWER) + "\n" if self.server.status == 200 else body
        self.send_response(self.server.status)
        if self.server.location:
            self.send_header("Location", self.server.location + self.path)
        self.send_header("Content-Length", str(len(reply.encode())))
        self.end_headers()
        self.wfile.write(reply.encode())

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def serve(stub: Stub) -> Iterator[Stub]:
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    try:
        yield stub
    finally:
        stub.shutdown()
        stub.server_close()


def make_llm(stub: Stub) -> LocalLlm:
    settings = LlmSettings(model="ollama_chat/fake", api_base=stub.url, timeout_s=15)
    return LocalLlm(settings, NullRecorder())


async def ask(llm: LocalLlm, stream: bool) -> str:
    content = types.Content(role="user", parts=[types.Part(text=PROMPT)])
    replies = [r async for r in llm.generate_content_async(LlmRequest(contents=[content]), stream)]
    parts = replies[-1].content.parts if replies[-1].content else None
    return "".join(part.text or "" for part in parts or [])


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("switch", [None, "DISABLE_AIOHTTP_TRANSPORT", "LITELLM_HTTP2"])
def test_proxy_settings_are_ignored(
    monkeypatch: pytest.MonkeyPatch, switch: str | None, stream: bool
) -> None:
    with serve(Stub()) as ollama, serve(Stub()) as proxy:
        for variable in ("HTTP_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(variable, proxy.url)
        monkeypatch.delenv("NO_PROXY", raising=False)
        if switch:
            monkeypatch.setenv(switch, "True")
        assert asyncio.run(ask(make_llm(ollama), stream)) == "hi"
        assert any(PROMPT in body for body in ollama.bodies)
        assert proxy.bodies == []


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("think", [None, False, True])
def test_ollama_is_told_whether_to_think(think: bool | None, stream: bool) -> None:
    # Left out of the request, Ollama lets a thinking model think, so "off" must be sent too.
    choice = {} if think is None else {"think": think}
    with serve(Stub()) as ollama:
        settings = LlmSettings(
            model="ollama_chat/fake", api_base=ollama.url, timeout_s=15, **choice
        )
        assert asyncio.run(ask(LocalLlm(settings, NullRecorder()), stream)) == "hi"
        requests = [json.loads(body) for body in ollama.bodies]
        # LiteLLM may also ask for model details, which has no messages.
        assert [r.get("think") for r in requests if "messages" in r] == [bool(think)]


@pytest.mark.parametrize("stream", [False, True])
def test_redirects_are_not_followed(stream: bool) -> None:
    with serve(Stub()) as elsewhere, serve(Stub(307, elsewhere.url)) as ollama:
        with pytest.raises(ModelCallError):
            asyncio.run(ask(make_llm(ollama), stream))
        assert any(PROMPT in body for body in ollama.bodies)
        assert elsewhere.bodies == []


def test_provider_error_text_stays_out_of_logs_when_an_agent_fails(
    caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)

    async def scenario(stub: Stub) -> None:
        runner = InMemoryRunner(agent=LlmAgent(name="a", model=make_llm(stub)), app_name="test")
        session = await runner.session_service.create_session(app_name="test", user_id="u")
        content = types.Content(role="user", parts=[types.Part(text=PROMPT)])
        async for _ in runner.run_async(user_id="u", session_id=session.id, new_message=content):
            pass

    with serve(Stub(500)) as ollama:
        with pytest.raises(ModelCallError) as raised:
            asyncio.run(scenario(ollama))
        assert any(PROMPT in body for body in ollama.bodies)
    error: BaseException | None = raised.value
    while error:
        assert PROMPT not in repr(error)
        error = error.__cause__ or error.__context__
    out, err = capfd.readouterr()
    assert "ModelCallError" in caplog.text, "ADK is expected to log the failure"
    assert PROMPT not in caplog.text + out + err
