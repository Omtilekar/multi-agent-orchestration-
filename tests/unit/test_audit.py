"""Agent runs on fakes, checked through what they leave in the audit database."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.models.lite_llm import LiteLLMClient
from google.adk.runners import InMemoryRunner
from google.adk.tools import FunctionTool
from google.genai import types
from litellm import ModelResponse

from harness.core.audit import MAX_ARGS_CHARS, MAX_TOOL_NAME_CHARS, AuditPlugin
from harness.llm import LlmSettings, LocalLlm, run_context
from harness.schemas import ModelCallRecord, ModelCallStatus, ToolCallRecord, ToolCallStatus
from harness.storage import AuditRepository, Database

MODEL = "ollama_chat/fake:8b"
BODY = "body-fixture-51be"


class Context:
    """The part of ADK's tool context that the plugin reads."""

    def __init__(self, agent_name: str) -> None:
        self.agent_name = agent_name


class ToolThenAnswer(LiteLLMClient):
    """Asks for `tool` in the first reply and answers in the second."""

    def __init__(self, tool: str, args: str) -> None:
        call = {"id": "c1", "type": "function", "function": {"name": tool, "arguments": args}}
        self.messages: list[dict[str, Any]] = [
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "assistant", "content": "done"},
        ]

    async def acompletion(self, model: Any, messages: Any, tools: Any, **kwargs: Any) -> Any:
        reply = self.messages.pop(0)
        return ModelResponse(model=MODEL, choices=[{"finish_reason": "stop", "message": reply}])


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "harness.db"


@pytest.fixture
def audit(path: Path) -> AuditRepository:
    return AuditRepository(Database(path))


async def run_agent(
    audit: AuditRepository, tool: Callable[..., Any], name: str = "", args: str = "{}"
) -> str:
    client = ToolThenAnswer(name or tool.__name__, args)
    model = LocalLlm(LlmSettings(model=MODEL), audit, llm_client=client)
    agent = LlmAgent(name="email", model=model, tools=[tool])
    runner = InMemoryRunner(app=App(name="test", root_agent=agent, plugins=[AuditPlugin(audit)]))
    session = await runner.session_service.create_session(app_name="test", user_id="u")
    question = types.Content(role="user", parts=[types.Part(text="hi")])
    answer = ""
    with run_context("run-1"):
        async for event in runner.run_async(
            user_id="u", session_id=session.id, new_message=question
        ):
            if event.is_final_response() and event.content and event.content.parts:
                answer = event.content.parts[0].text or ""
    return answer


def read_mail(query: str = "") -> dict[str, str]:
    """Read mail."""
    return {"subject": "s", "body": BODY}


def test_a_run_leaves_its_model_and_tool_calls_under_its_run_id(
    audit: AuditRepository, path: Path
) -> None:
    answer = asyncio.run(run_agent(audit, read_mail, args='{"query": "is:unread"}'))
    assert answer == "done"

    reopened = AuditRepository(Database(path))
    models = reopened.model_calls("run-1")
    assert [(c.model, c.status) for c in models] == [(MODEL, ModelCallStatus.OK)] * 2
    [call] = reopened.tool_calls("run-1")
    assert (call.agent, call.tool, call.status) == ("email", "read_mail", ToolCallStatus.OK)
    assert call.args == '{"query": "is:unread"}'
    expected = f'{{"body": "{BODY}", "subject": "s"}}'
    assert call.result_sha256 == hashlib.sha256(expected.encode()).hexdigest()
    assert models[0].finished_at <= call.finished_at <= models[1].finished_at
    assert reopened.tool_calls("run-2") == reopened.model_calls("run-2") == []


def test_tool_results_stay_out_of_the_database_and_the_logs(
    audit: AuditRepository, path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for name in (None, "google_adk", "LiteLLM", "harness"):
        caplog.set_level(logging.DEBUG, logger=name)
    asyncio.run(run_agent(audit, read_mail, args='{"query": "query-fixture"}'))
    assert BODY.encode() not in path.read_bytes()
    assert audit.tool_calls("run-1")
    assert BODY not in caplog.text
    assert "query-fixture" not in caplog.text


def test_long_arguments_are_cut(audit: AuditRepository) -> None:
    asyncio.run(run_agent(audit, read_mail, args=f'{{"query": "{"x" * 5000}"}}'))
    [call] = audit.tool_calls("run-1")
    assert len(call.args) == MAX_ARGS_CHARS


def test_a_failing_tool_is_recorded_without_its_message(audit: AuditRepository) -> None:
    def read_mail() -> str:
        """Read mail."""
        raise ConnectionError(BODY)

    with pytest.raises(ConnectionError):
        asyncio.run(run_agent(audit, read_mail))
    [call] = audit.tool_calls("run-1")
    assert (call.status, call.error_type) == (ToolCallStatus.ERROR, "ConnectionError")
    assert call.result_sha256 is None
    assert BODY not in call.model_dump_json()


def test_a_tool_name_the_model_made_up_is_recorded(audit: AuditRepository) -> None:
    assert asyncio.run(run_agent(audit, read_mail, name="send_mail")) == "done"
    [call] = audit.tool_calls("run-1")
    assert (call.tool, call.status) == ("send_mail", ToolCallStatus.ERROR)


def test_a_long_made_up_tool_name_is_cut(audit: AuditRepository) -> None:
    asyncio.run(run_agent(audit, read_mail, name="x" * 3000))
    [call] = audit.tool_calls("run-1")
    assert len(call.tool) == MAX_TOOL_NAME_CHARS


def test_a_call_without_a_required_argument_is_recorded_as_failed(audit: AuditRepository) -> None:
    def read_mail(query: str) -> str:
        """Read mail."""
        return BODY

    assert asyncio.run(run_agent(audit, read_mail)) == "done"
    [call] = audit.tool_calls("run-1")
    assert (call.status, call.error_type) == (ToolCallStatus.ERROR, "ErrorResult")


def test_a_result_that_cannot_be_hashed_is_still_recorded(audit: AuditRepository) -> None:
    class Odd:
        def __str__(self) -> str:
            raise RuntimeError

    async def scenario() -> None:
        plugin = AuditPlugin(audit)
        tool, context = FunctionTool(read_mail), Context(agent_name="email")
        for result in (b"\xff", Odd()):
            await plugin.before_tool_callback(tool=tool, tool_args={}, tool_context=context)
            await plugin.after_tool_callback(
                tool=tool, tool_args={}, tool_context=context, result=result
            )

    with run_context("run-1"):
        asyncio.run(scenario())
    recorded = audit.tool_calls("run-1")
    assert [bool(call.result_sha256) for call in recorded] == [True, False]


def test_a_cancelled_tool_is_recorded(audit: AuditRepository) -> None:
    async def scenario() -> None:
        started = asyncio.Event()

        async def read_mail() -> None:
            """Read mail."""
            started.set()
            await asyncio.sleep(30)

        run = asyncio.create_task(run_agent(audit, read_mail))
        await asyncio.wait_for(started.wait(), timeout=20)
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run

    asyncio.run(scenario())
    assert [c.status for c in audit.tool_calls("run-1")] == [ToolCallStatus.CANCELLED]


def test_a_broken_audit_log_does_not_lose_the_answer(
    audit: AuditRepository, path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path.write_bytes(b"not a database" * 100)
    assert asyncio.run(run_agent(audit, read_mail)) == "done"
    assert "tool_call record failed: DatabaseError (run run-1)" in caplog.text


def test_records_read_back_as_written(audit: AuditRepository) -> None:
    model_call = ModelCallRecord(
        run_id="r",
        model=MODEL,
        status=ModelCallStatus.ERROR,
        queue_wait_s=0.5,
        duration_s=2,
        prompt_tokens=11,
        error_type="Timeout",
    )
    tool_call = ToolCallRecord(
        run_id="r", agent="email", tool="t", status=ToolCallStatus.OK, duration_s=1, args="{}"
    )
    audit.record(model_call)
    audit.record_tool_call(tool_call)
    assert audit.model_calls("r") == [model_call]
    assert audit.tool_calls("r") == [tool_call]


def test_threads_can_write_at_the_same_time(audit: AuditRepository) -> None:
    call = ToolCallRecord(
        run_id="r", agent="email", tool="t", status=ToolCallStatus.OK, duration_s=0, args="{}"
    )
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(audit.record_tool_call, [call] * 40))
    assert len(audit.tool_calls("r")) == 40
