"""LocalLlm on a fake LiteLLM client: serialization, records, privacy and the ADK path."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from enum import StrEnum
from typing import Any

import litellm
import pytest
from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLLMClient
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.adk.tools import FunctionTool
from google.genai import types
from litellm import ModelResponse, ModelResponseStream
from pydantic import BaseModel

from harness.llm import LlmSettings, LocalLlm, ModelCallError, run_context
from harness.llm.gpu_lock import GPU_LOCK
from harness.schemas import ModelCallRecord, ModelCallStatus, SpanRecord

MODEL = "ollama_chat/fake:8b"
PROMPT = "prompt-fixture-7f3a"
REPLY = "reply-fixture-9c1d"


class ListRecorder:
    def __init__(self) -> None:
        self.calls: list[ModelCallRecord] = []

    def record(self, call: ModelCallRecord) -> None:
        self.calls.append(call)

    def record_span(self, span: SpanRecord) -> None:
        pass


def message(
    content: str | None = REPLY, tool: str | None = None, finish: str = "stop"
) -> ModelResponse:
    calls = [{"id": "c1", "type": "function", "function": {"name": tool, "arguments": "{}"}}]
    return ModelResponse(
        model=MODEL,
        choices=[
            {
                "finish_reason": "tool_calls" if tool else finish,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": calls if tool else None,
                },
            }
        ],
        usage={"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    )


async def chunks() -> AsyncIterator[ModelResponseStream]:
    for text, finish in [("reply-", None), ("fixture", None), ("-9c1d", "stop")]:
        await asyncio.sleep(0)
        yield ModelResponseStream(
            model=MODEL, choices=[{"delta": {"content": text}, "finish_reason": finish}]
        )


class FakeClient(LiteLLMClient):
    """Returns scripted replies and tracks how many calls are in flight."""

    active = 0
    peak = 0

    def __init__(self, *replies: ModelResponse | Exception, delay: float = 0) -> None:
        self.replies = list(replies)
        self.delay = delay
        self.requests: list[dict[str, Any]] = []

    async def acompletion(self, model: Any, messages: Any, tools: Any, **kwargs: Any) -> Any:
        self.requests.append({"model": model, "messages": messages, "tools": tools, **kwargs})
        FakeClient.active += 1
        FakeClient.peak = max(FakeClient.peak, FakeClient.active)
        try:
            await asyncio.sleep(self.delay)
        finally:
            FakeClient.active -= 1
        if kwargs.get("stream"):
            return chunks()
        reply = self.replies.pop(0) if self.replies else message()
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    FakeClient.active = FakeClient.peak = 0
    yield
    assert not GPU_LOCK.locked


@pytest.fixture
def recorder() -> ListRecorder:
    return ListRecorder()


def make_llm(recorder: ListRecorder, client: FakeClient | None = None) -> LocalLlm:
    return LocalLlm(LlmSettings(model=MODEL), recorder, llm_client=client or FakeClient())


def request(model: str | None = None) -> LlmRequest:
    content = types.Content(role="user", parts=[types.Part(text=PROMPT)])
    return LlmRequest(model=model, contents=[content])


def text_of(reply: LlmResponse) -> str:
    assert reply.content and reply.content.parts
    return "".join(part.text or "" for part in reply.content.parts)


async def ask(llm: LocalLlm, req: LlmRequest | None = None, stream: bool = False) -> str:
    replies = [r async for r in llm.generate_content_async(req or request(), stream)]
    return text_of(replies[-1])


def test_call_reaches_local_ollama_and_is_recorded(recorder: ListRecorder) -> None:
    client = FakeClient()

    async def scenario() -> str:
        with run_context("run-1"):
            return await ask(make_llm(recorder, client))

    assert asyncio.run(scenario()) == REPLY
    sent = client.requests[0]
    assert (sent["model"], sent["api_base"]) == (MODEL, "http://127.0.0.1:11434")
    assert (sent["timeout"], sent["num_ctx"]) == (300.0, 8192)
    [call] = recorder.calls
    assert (call.run_id, call.model, call.status) == ("run-1", MODEL, ModelCallStatus.OK)
    assert (call.prompt_tokens, call.output_tokens) == (11, 7)


def test_parallel_calls_never_overlap(recorder: ListRecorder) -> None:
    async def scenario() -> None:
        llms = [make_llm(recorder, FakeClient(delay=0.05)) for _ in range(2)]
        await asyncio.gather(*(ask(llm) for llm in llms))

    asyncio.run(scenario())
    assert FakeClient.peak == 1
    first, second = recorder.calls
    assert first.queue_wait_s < second.queue_wait_s


def test_streaming_yields_partials_then_the_whole_reply(recorder: ListRecorder) -> None:
    async def scenario() -> tuple[list[tuple[bool, bool]], str]:
        seen: list[tuple[bool, bool]] = []
        last = ""
        async for reply in make_llm(recorder).generate_content_async(request(), stream=True):
            seen.append((bool(reply.partial), GPU_LOCK.locked))
            last = text_of(reply)
        return seen, last

    seen, last = asyncio.run(scenario())
    assert last == REPLY
    assert (True, True) in seen
    assert seen[-1] == (False, False), "lock must be free when the complete reply arrives"
    assert [c.status for c in recorder.calls] == [ModelCallStatus.OK]


def test_error_releases_lock_and_is_recorded_without_its_message(recorder: ListRecorder) -> None:
    llm = make_llm(recorder, FakeClient(ConnectionError(PROMPT)))
    with pytest.raises(ModelCallError):
        asyncio.run(ask(llm))
    [call] = recorder.calls
    assert (call.status, call.error_type) == (ModelCallStatus.ERROR, "ConnectionError")
    assert PROMPT not in call.model_dump_json()


def test_cancel_releases_lock_while_running_and_while_queued(recorder: ListRecorder) -> None:
    async def scenario() -> None:
        llm = make_llm(recorder, FakeClient(delay=30))
        running, queued = (asyncio.create_task(ask(llm)) for _ in range(2))
        while not FakeClient.active:
            await asyncio.sleep(0.001)
        for task in (queued, running):
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(scenario())
    assert [c.status for c in recorder.calls] == [ModelCallStatus.CANCELLED] * 2


def test_stopping_a_stream_early_releases_lock(recorder: ListRecorder) -> None:
    async def scenario() -> None:
        replies = make_llm(recorder).generate_content_async(request(), stream=True)
        await anext(replies)
        assert GPU_LOCK.locked
        await replies.aclose()
        assert not GPU_LOCK.locked

    asyncio.run(scenario())
    assert [c.status for c in recorder.calls] == [ModelCallStatus.ABANDONED]


@pytest.mark.parametrize("model", ["ollama/fake:8b", "gemini-3.5-flash", "ollama_chat/x:cloud"])
def test_request_cannot_override_with_a_non_local_model(recorder: ListRecorder, model: str) -> None:
    client = FakeClient()
    with pytest.raises(ValueError):
        asyncio.run(ask(make_llm(recorder, client), request(model)))
    assert client.requests == []
    assert [c.status for c in recorder.calls] == [ModelCallStatus.ERROR]


@pytest.mark.parametrize("options", [{"extra_body": {"model": "x:cloud"}}, {"headers": {"a": "b"}}])
def test_request_cannot_rewrite_the_http_call(
    recorder: ListRecorder, options: dict[str, Any]
) -> None:
    client = FakeClient()
    req = request()
    req.config.http_options = types.HttpOptions(**options)
    with pytest.raises(ValueError):
        asyncio.run(ask(make_llm(recorder, client), req))
    assert client.requests == []


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("api_base", "http://example.com"),
        ("model_alias_map", {MODEL: "x:cloud"}),
        ("success_callback", [print]),
        ("callbacks", ["langfuse"]),
    ],
)
def test_litellm_globals_that_expose_prompts_are_refused(
    recorder: ListRecorder, monkeypatch: pytest.MonkeyPatch, name: str, value: object
) -> None:
    monkeypatch.setattr(litellm, name, value)
    client = FakeClient()
    with pytest.raises(RuntimeError):
        asyncio.run(ask(make_llm(recorder, client)))
    assert client.requests == []


def test_model_reported_error_is_recorded(recorder: ListRecorder) -> None:
    asyncio.run(ask(make_llm(recorder, FakeClient(message(finish="length")))))
    [call] = recorder.calls
    assert (call.status, call.error_type) == (ModelCallStatus.ERROR, "MAX_TOKENS")


def test_broken_recorder_neither_loses_the_answer_nor_hides_the_error() -> None:
    class BrokenRecorder(ListRecorder):
        def record(self, call: ModelCallRecord) -> None:
            raise OSError("disk full")

        def record_span(self, span: SpanRecord) -> None:
            raise OSError("disk full")

    assert asyncio.run(ask(make_llm(BrokenRecorder()))) == REPLY
    with pytest.raises(ModelCallError):
        asyncio.run(ask(make_llm(BrokenRecorder(), FakeClient(ConnectionError()))))


def test_breaking_out_of_a_stream_frees_the_lock(recorder: ListRecorder) -> None:
    async def scenario() -> None:
        async for _ in make_llm(recorder).generate_content_async(request(), stream=True):
            break
        await asyncio.wait_for(ask(make_llm(recorder)), timeout=5)

    asyncio.run(scenario())
    assert [c.status for c in recorder.calls] == [ModelCallStatus.ABANDONED, ModelCallStatus.OK]


def test_personal_text_never_reaches_the_logs(
    recorder: ListRecorder,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    for name in (None, "google_adk", "google_adk.google.adk.models.lite_llm", "LiteLLM", "harness"):
        caplog.set_level(logging.DEBUG, logger=name)
    asyncio.run(run_agent(make_agent(make_llm(recorder))))
    asyncio.run(ask(make_llm(recorder), stream=True))
    with pytest.raises(ModelCallError):
        asyncio.run(ask(make_llm(recorder, FakeClient(ConnectionError(PROMPT)))))
    out, err = capfd.readouterr()
    assert len(recorder.calls) == 3
    logged = caplog.text + out + err
    assert PROMPT not in logged
    assert REPLY not in logged


async def run_agent(agent: LlmAgent) -> str:
    runner = InMemoryRunner(agent=agent, app_name="test")
    session = await runner.session_service.create_session(app_name="test", user_id="u")
    content = types.Content(role="user", parts=[types.Part(text=PROMPT)])
    answer = ""
    async for event in runner.run_async(user_id="u", session_id=session.id, new_message=content):
        if event.is_final_response() and event.content and event.content.parts:
            answer = event.content.parts[0].text or ""
    return answer


def make_agent(llm: LocalLlm, *tools: Callable[..., Any]) -> LlmAgent:
    return LlmAgent(name="helper", model=llm, instruction="Answer briefly.", tools=list(tools))


def test_one_agent_app_answers(recorder: ListRecorder) -> None:
    assert asyncio.run(run_agent(make_agent(make_llm(recorder)))) == REPLY
    assert len(recorder.calls) == 1


def test_tool_that_calls_a_model_does_not_deadlock(recorder: ListRecorder) -> None:
    inner = make_llm(recorder)

    async def look_up() -> str:
        """Look something up."""
        return await ask(inner)

    outer = make_llm(recorder, FakeClient(message(None, tool="look_up"), message("done")))

    async def scenario() -> str:
        return await asyncio.wait_for(run_agent(make_agent(outer, look_up)), timeout=20)

    assert asyncio.run(scenario()) == "done"
    assert [c.status for c in recorder.calls] == [ModelCallStatus.OK] * 3


class Color(StrEnum):
    RED = "red"


class Pen(BaseModel):
    color: Color


def draw(pens: list[Pen], background: Color) -> str:
    """Draw."""
    return ""


def test_nested_tool_types_are_written_out(recorder: ListRecorder) -> None:
    client = FakeClient()
    req = request()
    req.append_tools([FunctionTool(draw)])
    asyncio.run(ask(make_llm(recorder, client), req))
    [tool] = client.requests[0]["tools"]
    sent = tool["function"]["parameters"]
    assert "$" not in str(sent)
    assert sent["properties"]["background"]["enum"] == ["red"]
    assert sent["properties"]["pens"]["items"]["properties"]["color"]["enum"] == ["red"]


def test_a_tool_type_that_contains_itself_is_refused(recorder: ListRecorder) -> None:
    schema = {
        "type": "object",
        "properties": {"root": {"$ref": "#/$defs/Node"}},
        "$defs": {"Node": {"properties": {"next": {"$ref": "#/$defs/Node"}}}},
    }
    declaration = types.FunctionDeclaration(name="walk", parameters_json_schema=schema)
    req = request()
    req.config.tools = [types.Tool(function_declarations=[declaration])]
    with pytest.raises(ValueError, match="contains itself"):
        asyncio.run(ask(make_llm(recorder), req))
